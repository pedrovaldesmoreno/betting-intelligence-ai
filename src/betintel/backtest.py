"""Backtesting walk-forward de Dixon-Coles frente a las cuotas del mercado.

Protocolo (Skill ``model-validation``):

- El modelo se reajusta cada ``refit_days`` días con ``as_of`` = inicio del bloque, de modo
  que cada predicción solo usa partidos ANTERIORES (``fit_dixon_coles`` lo impone).
- Métricas sobre exactamente los mismos partidos para modelo y referencias.
- Las apuestas simuladas usan cuotas de APERTURA de bet365; las de cierre solo sirven de
  referencia (calidad y CLV).
- Cada umbral de EV probado es una variante: se informa del número de variantes.

Todos los resultados se etiquetan como ``simulated`` (apuestas simuladas) o
``historical_reference`` (referencias de mercado). Rendimiento histórico ≠ futuro.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

from betintel import odds as odds_mod
from betintel.models.dixon_coles import fit_dixon_coles
from betintel.models.markets import Leg, effective_prob

OUTCOMES = ("home", "draw", "away")
REFERENCES = {
    "bet365_close": ("B365CH", "B365CD", "B365CA"),
    "pinnacle_close": ("PSCH", "PSCD", "PSCA"),
    "bet365_open": ("B365H", "B365D", "B365A"),
}
OPEN_1X2 = ("B365H", "B365D", "B365A")
CLOSE_1X2 = ("B365CH", "B365CD", "B365CA")
OPEN_OU = ("B365>2.5", "B365<2.5")
CLOSE_OU = ("B365C>2.5", "B365C<2.5")
EPS = 1e-15


# ---------------------------------------------------------------------- métricas

def log_loss(probs: np.ndarray, outcome: np.ndarray) -> float:
    """Media de -log p(resultado). ``probs`` (n, k), ``outcome`` índices (n,)."""
    p = np.clip(probs[np.arange(len(outcome)), outcome], EPS, 1.0)
    return float(-np.log(p).mean())


def brier(probs: np.ndarray, outcome: np.ndarray) -> float:
    """Brier multiclase: media de Σ_k (p_k − y_k)²."""
    y = np.eye(probs.shape[1])[outcome]
    return float(((probs - y) ** 2).sum(axis=1).mean())


def rps(probs: np.ndarray, outcome: np.ndarray) -> float:
    """Ranked Probability Score (ordinal: local < empate < visitante)."""
    y = np.eye(probs.shape[1])[outcome]
    cp, cy = np.cumsum(probs, axis=1)[:, :-1], np.cumsum(y, axis=1)[:, :-1]
    return float(((cp - cy) ** 2).sum(axis=1).mean() / (probs.shape[1] - 1))


def calibration_table(p: np.ndarray, y: np.ndarray, bins: int = 10) -> tuple[list[dict[str, float]], float]:
    """Tabla de fiabilidad por tramos de probabilidad y ECE (error de calibración esperado)."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    rows, ece = [], 0.0
    for b in range(bins):
        mask = idx == b
        if not mask.any():
            continue
        mp, fy = float(p[mask].mean()), float(y[mask].mean())
        rows.append({"bin_low": float(edges[b]), "bin_high": float(edges[b + 1]), "n": int(mask.sum()),
                     "mean_pred": mp, "observed": fy})
        ece += mask.mean() * abs(mp - fy)
    return rows, float(ece)


def bootstrap_roi(profits: np.ndarray, n_boot: int = 2000, seed: int = 0) -> tuple[float, float]:
    """IC 95 % del ROI (stake 1 por apuesta) remuestreando apuestas."""
    if len(profits) == 0:
        return (math.nan, math.nan)
    rng = np.random.default_rng(seed)
    samples = rng.choice(profits, size=(n_boot, len(profits)), replace=True).mean(axis=1)
    return float(np.quantile(samples, 0.025)), float(np.quantile(samples, 0.975))


# ---------------------------------------------------------------------- walk-forward

@dataclass
class BacktestConfig:
    xi: float = 0.0019
    refit_days: int = 7
    min_train_matches: int = 300
    ev_thresholds: Sequence[float] = (0.0, 0.03, 0.05, 0.10)
    n_boot: int = 2000
    seed: int = 0


@dataclass
class Predictions:
    frame: pd.DataFrame
    n_fits: int
    skipped_unknown_team: int
    fit_log: list[dict[str, Any]] = field(default_factory=list)


def walk_forward(df: pd.DataFrame, cfg: BacktestConfig) -> Predictions:
    """Predice cada partido con un modelo ajustado solo con partidos anteriores.

    ``df``: salida de ``football_data.load_many`` (una liga). Devuelve una fila por
    partido predicho con ``p_home``, ``p_draw``, ``p_away``, ``p_over25`` y ``fit_as_of``.
    """
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    if len(df) <= cfg.min_train_matches:
        raise ValueError("No hay partidos para evaluar tras el periodo de entrenamiento mínimo")
    start = df.loc[cfg.min_train_matches, "date"].normalize()
    end = df["date"].max()
    rows: list[dict[str, Any]] = []
    fits, skipped, log = 0, 0, []
    block_start = start
    while block_start <= end:
        block_end = block_start + timedelta(days=cfg.refit_days)
        train = df[df["date"] < block_start]
        test = df[(df["date"] >= block_start) & (df["date"] < block_end)]
        if len(test):
            model = fit_dixon_coles(
                train["home"].tolist(), train["away"].tolist(), train["hg"].tolist(), train["ag"].tolist(),
                [d.date() for d in train["date"]], as_of=block_start.date(), xi=cfg.xi,
                estimate_uncertainty=False,
            )
            fits += 1
            log.append({"as_of": block_start.date().isoformat(), "n_train": len(train),
                        "last_train_date": train["date"].max().date().isoformat(), "n_test": len(test)})
            for i, r in test.iterrows():
                try:
                    m = model.predict_matrix(r["home"], r["away"])
                except KeyError:
                    skipped += 1
                    continue
                probs = [effective_prob(m, Leg("match_result", o), 2.0) for o in OUTCOMES]
                over = effective_prob(m, Leg("total_goals", "over", 2.5), 2.0)
                rows.append({"idx": i, "fit_as_of": block_start, "p_home": probs[0], "p_draw": probs[1],
                             "p_away": probs[2], "p_over25": over})
        block_start = block_end
    pred = pd.DataFrame(rows).set_index("idx")
    frame = df.join(pred, how="inner")
    return Predictions(frame, fits, skipped, log)


def check_no_leakage(pred: Predictions) -> bool:
    """Cada predicción usa un modelo con corte estrictamente anterior o igual al día del partido,
    y cada ajuste usó solo partidos anteriores a su corte."""
    f = pred.frame
    ok_pred = bool((f["fit_as_of"] <= f["date"]).all())
    ok_fit = all(e["last_train_date"] < e["as_of"] for e in pred.fit_log)
    return ok_pred and ok_fit


# ---------------------------------------------------------------------- evaluación

def _outcome(f: pd.DataFrame) -> np.ndarray:
    return np.where(f["hg"] > f["ag"], 0, np.where(f["hg"] == f["ag"], 1, 2))


def _devig_rows(f: pd.DataFrame, cols: Sequence[str]) -> np.ndarray:
    return np.array([odds_mod.devig_multiplicative(list(row)) for row in f[list(cols)].to_numpy()])


def _metrics(probs: np.ndarray, y: np.ndarray) -> dict[str, float]:
    return {"log_loss": log_loss(probs, y), "brier": brier(probs, y), "rps": rps(probs, y)}


def _simulate(f: pd.DataFrame, model_probs: np.ndarray, open_cols: Sequence[str], close_cols: Sequence[str] | None,
              won: np.ndarray, threshold: float, cfg: BacktestConfig) -> dict[str, Any]:
    """Apuesta 1 unidad a cada opción con EV del modelo ≥ umbral, a cuota de apertura."""
    o = f[list(open_cols)].to_numpy(dtype=float)
    ev = model_probs * o - 1.0
    bet = ev >= threshold
    profit = np.where(won, o - 1.0, -1.0)[bet]
    out: dict[str, Any] = {"label": "simulated", "ev_threshold": threshold, "n_bets": int(bet.sum())}
    if bet.sum() == 0:
        return out | {"roi": None, "roi_ci95": None, "hit_rate": None, "avg_odds": None, "clv": None}
    lo, hi = bootstrap_roi(profit, cfg.n_boot, cfg.seed)
    out |= {"roi": float(profit.mean()), "roi_ci95": [lo, hi], "hit_rate": float(won[bet].mean()),
            "avg_odds": float(o[bet].mean()), "profit_units": float(profit.sum())}
    if close_cols and all(c in f.columns for c in close_cols):
        c = f[list(close_cols)].to_numpy(dtype=float)
        clv = (o / c - 1.0)[bet]
        out["clv"] = float(np.nanmean(clv)) if np.isfinite(clv).any() else None
    else:
        out["clv"] = None
    cum = np.cumsum(profit)
    out["max_drawdown_units"] = float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max())
    return out


def evaluate(pred: Predictions, cfg: BacktestConfig) -> dict[str, Any]:
    """Métricas del modelo y referencias en los mismos partidos + apuestas simuladas."""
    f = pred.frame
    y = _outcome(f)
    model = f[["p_home", "p_draw", "p_away"]].to_numpy()

    avail = {name: cols for name, cols in REFERENCES.items() if all(c in f.columns for c in cols)}
    mask = np.ones(len(f), dtype=bool)
    for cols in avail.values():
        mask &= f[list(cols)].notna().all(axis=1).to_numpy() & (f[list(cols)] > 1).all(axis=1).to_numpy()
    fm, ym, mm = f[mask], y[mask], model[mask]
    if len(fm) == 0:
        raise ValueError("Ningún partido tiene todas las cuotas de referencia")

    # Frecuencias base: proporción de 1/X/2 en el periodo de entrenamiento inicial (sin mirar el test).
    first = pred.fit_log[0]
    hist = f.attrs.get("train_outcome_freq")
    if hist is None:
        raise ValueError("Faltan las frecuencias base del periodo de entrenamiento (usar run())")
    base = np.asarray(hist, dtype=float)
    results: dict[str, Any] = {
        "model_1x2": {"label": "simulated", **_metrics(mm, ym)},
        "base_rates": {"label": "historical_reference", **_metrics(np.tile(base, (len(ym), 1)), ym)},
    }
    for name, cols in avail.items():
        results[name] = {"label": "historical_reference", **_metrics(_devig_rows(fm, cols), ym)}

    cal_rows, ece = calibration_table(mm[:, 0], (ym == 0).astype(float))
    won_1x2 = np.eye(3, dtype=bool)[ym]
    sims_1x2 = [_simulate(fm, mm, OPEN_1X2, CLOSE_1X2, won_1x2, t, cfg) for t in cfg.ev_thresholds] \
        if all(c in fm.columns for c in OPEN_1X2) else []

    ou: dict[str, Any] = {}
    if all(c in f.columns for c in OPEN_OU):
        g = f[f[list(OPEN_OU)].notna().all(axis=1) & (f[list(OPEN_OU)] > 1).all(axis=1)]
        over = (g["hg"] + g["ag"] > 2.5).to_numpy()
        pm = np.column_stack([g["p_over25"], 1 - g["p_over25"]])
        yo = np.where(over, 0, 1)
        ou = {"n_matches": int(len(g)), "model": {"label": "simulated", "log_loss": log_loss(pm, yo), "brier": brier(pm, yo)}}
        ref_cols = CLOSE_OU if all(c in g.columns for c in CLOSE_OU) else OPEN_OU
        gr = g[g[list(ref_cols)].notna().all(axis=1)]
        if len(gr):
            ref = _devig_rows(gr, ref_cols)
            yr = np.where((gr["hg"] + gr["ag"] > 2.5).to_numpy(), 0, 1)
            ou[f"bet365_{'close' if ref_cols == CLOSE_OU else 'open'}"] = {
                "label": "historical_reference", "log_loss": log_loss(ref, yr), "brier": brier(ref, yr), "n": int(len(gr))}
        won_ou = np.column_stack([over, ~over])
        close = CLOSE_OU if all(c in g.columns for c in CLOSE_OU) else None
        ou["simulations"] = [_simulate(g, pm, OPEN_OU, close, won_ou, t, cfg) for t in cfg.ev_thresholds]

    best_ref = min((k for k in results if k not in ("model_1x2", "base_rates")),
                   key=lambda k: results[k]["log_loss"], default=None)
    beats = best_ref is not None and results["model_1x2"]["log_loss"] < results[best_ref]["log_loss"]
    n_variants = len(cfg.ev_thresholds) * (2 if ou else 1)
    verdict = _verdict(results, best_ref, beats, sims_1x2, ou.get("simulations", []), n_variants)
    return {
        "config": {"xi": cfg.xi, "refit_days": cfg.refit_days, "min_train_matches": cfg.min_train_matches,
                   "ev_thresholds": list(cfg.ev_thresholds), "n_boot": cfg.n_boot, "seed": cfg.seed},
        "period": {"first": f["date"].min().date().isoformat(), "last": f["date"].max().date().isoformat()},
        "n_predicted": int(len(f)), "n_compared": int(len(fm)), "n_fits": pred.n_fits,
        "skipped_unknown_team": pred.skipped_unknown_team, "first_fit": first,
        "no_leakage": check_no_leakage(pred),
        "metrics_1x2": results, "best_reference": best_ref, "model_beats_best_reference": beats,
        "calibration_home": {"label": "simulated", "ece": ece, "table": cal_rows},
        "simulations_1x2": sims_1x2, "over_under_25": ou, "n_variants_tested": n_variants,
        "verdict": verdict,
        "disclaimer": "Resultados históricos simulados. No implican rentabilidad futura.",
    }


def _verdict(results: dict[str, Any], best_ref: str | None, beats: bool, sims_1x2: list[dict[str, Any]],
             sims_ou: list[dict[str, Any]], n_variants: int) -> str:
    m = results["model_1x2"]["log_loss"]
    parts = []
    if best_ref:
        r = results[best_ref]["log_loss"]
        parts.append(f"Log loss 1X2 del modelo {m:.4f} frente a {r:.4f} de {best_ref}: "
                     + ("el modelo es MEJOR que la referencia más exigente." if beats else
                        "el modelo NO supera a la referencia más exigente; el 'valor' que detecte es "
                        "probablemente error del modelo."))
    positive = [s for s in sims_1x2 + sims_ou if s.get("roi_ci95") and s["roi_ci95"][0] > 0]
    if positive:
        parts.append(f"{len(positive)} de {n_variants} variantes tienen IC 95 % del ROI por encima de 0; "
                     "con varias variantes probadas, puede ser azar: confirmar fuera de muestra.")
    else:
        parts.append(f"Ninguna de las {n_variants} variantes de apuesta tiene un IC 95 % del ROI por encima de 0: "
                     "no hay evidencia de rentabilidad.")
    return " ".join(parts)


def run(df: pd.DataFrame, cfg: BacktestConfig) -> dict[str, Any]:
    pred = walk_forward(df, cfg)
    train0 = df.sort_values("date", kind="stable").iloc[: cfg.min_train_matches]
    y0 = _outcome(train0)
    pred.frame.attrs["train_outcome_freq"] = [float((y0 == k).mean()) for k in range(3)]
    return evaluate(pred, cfg)
