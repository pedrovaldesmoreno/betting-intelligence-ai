"""Estrategia "casa precisa frente a casa blanda" (validación walk-forward).

Idea: en el momento de decidir, la probabilidad se toma del mercado de Pinnacle sin margen
(cuota previa al cierre, ``PSH/PSD/PSA`` y ``P>2.5/P<2.5`` en football-data.co.uk, recogidas a
la vez que la previa de bet365). Se apuesta 1 unidad a la cuota previa de bet365 cuando
``p_pinnacle · cuota_bet365 − 1 ≥ umbral``.

Protocolo sin fugas:

- El umbral y el método de des-margenado se eligen SOLO en el periodo de validación
  (máximo ROI con al menos ``min_bets`` apuestas); el test se evalúa una única vez.
- Ninguna columna de cierre (``*C*``) entra en la decisión; el cierre solo mide el CLV.
- IC del ROI por bootstrap de bloques semanales.

Resultados ``simulated``. Rendimiento histórico ≠ rentabilidad futura.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd

from betintel.backtest import (
    _devig_rows,
    _ll_rows,
    _outcome,
    _valid,
    bootstrap_mean_ci,
    bootstrap_roi,
    log_loss,
    week_blocks,
)

MARKETS: dict[str, dict[str, Any]] = {
    "1x2": {"sharp": ("PSH", "PSD", "PSA"), "soft": ("B365H", "B365D", "B365A"),
            "soft_close": ("B365CH", "B365CD", "B365CA"), "sharp_close": ("PSCH", "PSCD", "PSCA")},
    "over_under_25": {"sharp": ("P>2.5", "P<2.5"), "soft": ("B365>2.5", "B365<2.5"),
                      "soft_close": ("B365C>2.5", "B365C<2.5"), "sharp_close": ("PC>2.5", "PC<2.5")},
}
DEFAULT_THRESHOLDS = (0.0, 0.02, 0.04, 0.06)
DEVIG = ("multiplicative", "shin")


def _won(f: pd.DataFrame, market: str) -> np.ndarray:
    if market == "1x2":
        return np.eye(3, dtype=bool)[_outcome(f)]
    over = (f["hg"] + f["ag"] > 2.5).to_numpy()
    return np.column_stack([over, ~over])


def simulate(f: pd.DataFrame, market: str, threshold: float, method: str, n_boot: int = 2000,
             seed: int = 0) -> dict[str, Any]:
    """Apuestas a la cuota previa de bet365 con EV ≥ umbral según Pinnacle previo sin margen."""
    spec = MARKETS[market]
    ok = _valid(f, spec["sharp"]) & _valid(f, spec["soft"])
    g = f[ok]
    out: dict[str, Any] = {"label": "simulated", "market": market, "threshold": threshold, "devig": method,
                           "n_matches": int(len(g)), "n_bets": 0, "roi": None, "roi_ci95": None, "clv_bet365": None,
                           "clv_pinnacle": None}
    if not len(g):
        return out
    p = _devig_rows(g, spec["sharp"], method)
    o = g[list(spec["soft"])].to_numpy(dtype=float)
    bet = p * o - 1.0 >= threshold
    out["n_bets"] = int(bet.sum())
    if not bet.any():
        return out
    won = _won(g, market)
    pm = np.where(bet, np.where(won, o - 1.0, -1.0), 0.0)
    per_profit, per_stake = pm.sum(axis=1), bet.sum(axis=1).astype(float)
    keep = per_stake > 0
    out["roi"] = float(pm.sum() / bet.sum())
    out["roi_ci95"] = list(bootstrap_roi(per_profit[keep], n_boot, seed, per_stake[keep], week_blocks(g["date"])[keep]))
    out["avg_odds"] = float(o[bet].mean())
    out["hit_rate"] = float(won[bet].mean())
    out["profit_units"] = float(pm.sum())
    for name, cols in (("clv_bet365", spec["soft_close"]), ("clv_pinnacle", spec["sharp_close"])):
        okc = _valid(g, cols)
        sel = bet & okc[:, None]
        if sel.any():
            pc = np.zeros_like(o)
            pc[okc] = _devig_rows(g[okc], cols)
            out[name] = float((pc * o - 1.0)[sel].mean())
    return out


def quality(f: pd.DataFrame, n_boot: int = 2000, seed: int = 0) -> dict[str, Any]:
    """Log loss 1X2 de Pinnacle previo frente al cierre de bet365 en las mismas filas
    (¿cuánta información del cierre tiene ya la cuota disponible al decidir?)."""
    spec = MARKETS["1x2"]
    ok = _valid(f, spec["sharp"]) & _valid(f, spec["soft_close"]) & _valid(f, spec["soft"])
    if not ok.any():
        return {}
    g, y = f[ok], _outcome(f[ok])
    ps, bo, bc = (_devig_rows(g, spec[k]) for k in ("sharp", "soft", "soft_close"))
    diff = _ll_rows(ps, y) - _ll_rows(bc, y)
    return {"label": "historical_reference", "n": int(ok.sum()), "pinnacle_pre_log_loss": log_loss(ps, y),
            "bet365_pre_log_loss": log_loss(bo, y), "bet365_close_log_loss": log_loss(bc, y),
            "pinnacle_pre_minus_bet365_close": float(diff.mean()),
            "ci95": list(bootstrap_mean_ci(diff, n_boot, seed, week_blocks(g["date"])))}


def choose(f_val: pd.DataFrame, market: str, thresholds: Sequence[float], min_bets: int,
           n_boot: int, seed: int) -> dict[str, Any]:
    """Umbral y método con mayor ROI en VALIDACIÓN (con al menos ``min_bets`` apuestas)."""
    grid = [simulate(f_val, market, t, m, n_boot, seed) for t, m in itertools.product(thresholds, DEVIG)]
    eligible = [s for s in grid if s["n_bets"] >= min_bets]
    best = max(eligible, key=lambda s: s["roi"]) if eligible else None
    return {"grid": grid, "chosen": None if best is None else {"threshold": best["threshold"], "devig": best["devig"]}}


def status_of(sim: dict[str, Any]) -> str:
    """``beats_market`` solo si el IC 95 % del ROI en test queda por encima de 0."""
    ci = sim.get("roi_ci95")
    if not ci:
        return "not_validated"
    return "beats_market" if ci[0] > 0 else "worse_than_market" if ci[1] < 0 else "inconclusive"


def run(df: pd.DataFrame, validation_until: pd.Timestamp, thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
        min_bets: int = 100, n_boot: int = 2000, seed: int = 0) -> dict[str, Any]:
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    val, test = df[df["date"] < validation_until], df[df["date"] >= validation_until]
    if not len(val) or not len(test):
        raise ValueError("Hacen falta partidos antes y después de validation_until")
    res: dict[str, Any] = {
        "strategy": "pinnacle_pre_vs_bet365_pre",
        "validation_period": {"first": val["date"].min().date().isoformat(), "last": val["date"].max().date().isoformat()},
        "test_period": {"first": test["date"].min().date().isoformat(), "last": test["date"].max().date().isoformat()},
        "quality_test": quality(test, n_boot, seed), "markets": {},
        "n_variants_validated": len(thresholds) * len(DEVIG) * len(MARKETS),
        "disclaimer": "Resultados históricos simulados. No implican rentabilidad futura.",
    }
    statuses = []
    for market in MARKETS:
        ch = choose(val, market, thresholds, min_bets, n_boot, seed)
        entry: dict[str, Any] = {"validation": ch}
        if ch["chosen"] is None:
            entry |= {"test": None, "status": "not_validated",
                      "reason": f"Ninguna variante con al menos {min_bets} apuestas en validación"}
        else:
            t = simulate(test, market, ch["chosen"]["threshold"], ch["chosen"]["devig"], n_boot, seed)
            entry |= {"test": t, "status": status_of(t)}
            # Todas las variantes en test, solo como información (no se usan para decidir).
            entry["test_all_variants"] = [simulate(test, market, th, m, n_boot, seed)
                                          for th, m in itertools.product(thresholds, DEVIG)]
        statuses.append(entry["status"])
        res["markets"][market] = entry
    res["status"] = ("beats_market" if any(s == "beats_market" for s in statuses)
                     else "inconclusive" if "inconclusive" in statuses else
                     "worse_than_market" if "worse_than_market" in statuses else "not_validated")
    return res
