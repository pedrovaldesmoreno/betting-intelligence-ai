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


def bootstrap_roi(profits: np.ndarray, n_boot: int = 2000, seed: int = 0,
                  stakes: np.ndarray | None = None) -> tuple[float, float]:
    """IC 95 % del ROI. Si se pasan ``stakes``, cada elemento es un PARTIDO (beneficio y
    stake totales del partido) y se remuestrean partidos, no apuestas sueltas."""
    if len(profits) == 0:
        return (math.nan, math.nan)
    st = np.ones_like(profits) if stakes is None else stakes
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(profits), size=(n_boot, len(profits)))
    samples = profits[idx].sum(axis=1) / st[idx].sum(axis=1)
    return float(np.quantile(samples, 0.025)), float(np.quantile(samples, 0.975))


def bootstrap_mean_ci(values: np.ndarray, n_boot: int = 2000, seed: int = 0) -> tuple[float, float]:
    """IC 95 % de la media remuestreando observaciones (partidos)."""
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(values), size=(n_boot, len(values)))
    m = values[idx].mean(axis=1)
    return float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))


def calibration_equal_mass(p: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    """ECE con tramos de igual número de observaciones (más estable que tramos de igual ancho)."""
    order = np.argsort(p, kind="stable")
    ece = 0.0
    for chunk in np.array_split(order, bins):
        if len(chunk):
            ece += len(chunk) / len(p) * abs(p[chunk].mean() - y[chunk].mean())
    return float(ece)


# ---------------------------------------------------------------------- walk-forward

@dataclass
class BacktestConfig:
    xi: float = 0.0019
    refit_days: int = 7
    min_train_matches: int = 380
    ev_thresholds: Sequence[float] = (0.0, 0.03, 0.05, 0.10)
    n_boot: int = 2000
    seed: int = 0


@dataclass
class Predictions:
    frame: pd.DataFrame
    n_fits: int
    n_promoted_prior: int
    fit_log: list[dict[str, Any]] = field(default_factory=list)


def walk_forward(df: pd.DataFrame, cfg: BacktestConfig, start: pd.Timestamp | None = None,
                 end: pd.Timestamp | None = None) -> Predictions:
    """Predice cada partido de [start, end) con un modelo ajustado solo con partidos anteriores.

    Por defecto ``start`` es la fecha del partido nº ``min_train_matches``. Los equipos sin
    historial (ascendidos en su debut) usan ``promoted_prior`` y se marcan.
    """
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    if len(df) <= cfg.min_train_matches:
        raise ValueError("No hay partidos para evaluar tras el periodo de entrenamiento mínimo")
    start = (start if start is not None else df.loc[cfg.min_train_matches, "date"]).normalize()
    end = end if end is not None else df["date"].max() + timedelta(days=1)
    rows: list[dict[str, Any]] = []
    fits, promoted, log = 0, 0, []
    block_start = start
    while block_start < end:
        block_end = min(block_start + timedelta(days=cfg.refit_days), end)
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
                prior = r["home"] not in model.teams or r["away"] not in model.teams
                promoted += int(prior)
                m = model.predict_matrix(r["home"], r["away"], allow_prior=True)
                probs = [effective_prob(m, Leg("match_result", o), 2.0) for o in OUTCOMES]
                over = effective_prob(m, Leg("total_goals", "over", 2.5), 2.0)
                rows.append({"idx": i, "fit_as_of": block_start, "p_home": probs[0], "p_draw": probs[1],
                             "p_away": probs[2], "p_over25": over, "promoted_prior": prior})
        block_start = block_end
    if not rows:
        raise ValueError("No hay partidos en el periodo de evaluación")
    pred = pd.DataFrame(rows).set_index("idx")
    return Predictions(df.join(pred, how="inner"), fits, promoted, log)


def check_no_leakage(pred: Predictions) -> bool:
    """Cada predicción usa un modelo con corte ≤ día del partido, y cada ajuste usó solo
    partidos anteriores a su corte."""
    f = pred.frame
    ok_pred = bool((f["fit_as_of"] <= f["date"]).all())
    ok_fit = all(e["last_train_date"] < e["as_of"] for e in pred.fit_log)
    return ok_pred and ok_fit


def tune_xi(df: pd.DataFrame, cfg: BacktestConfig, grid: Sequence[float], until: pd.Timestamp) -> dict[str, Any]:
    """Elige xi por log loss 1X2 en el periodo de VALIDACIÓN [min_train, until), anterior al test."""
    scores = {}
    for xi in grid:
        pred = walk_forward(df, replace_xi(cfg, xi), end=until)
        f = pred.frame
        scores[xi] = log_loss(f[["p_home", "p_draw", "p_away"]].to_numpy(), _outcome(f))
    best = min(scores, key=lambda k: scores[k])
    return {"grid": list(grid), "validation_log_loss": {str(k): v for k, v in scores.items()}, "chosen_xi": best,
            "validation_until": until.date().isoformat()}


def replace_xi(cfg: BacktestConfig, xi: float) -> BacktestConfig:
    return BacktestConfig(xi, cfg.refit_days, cfg.min_train_matches, cfg.ev_thresholds, cfg.n_boot, cfg.seed)


# ---------------------------------------------------------------------- evaluación

def _outcome(f: pd.DataFrame) -> np.ndarray:
    return np.where(f["hg"] > f["ag"], 0, np.where(f["hg"] == f["ag"], 1, 2))


def _devig_rows(f: pd.DataFrame, cols: Sequence[str], method: str = "multiplicative") -> np.ndarray:
    fn = odds_mod.DEVIG_METHODS[method]
    return np.array([fn(list(row)) for row in f[list(cols)].to_numpy(dtype=float)])


def _valid(f: pd.DataFrame, cols: Sequence[str]) -> np.ndarray:
    if not all(c in f.columns for c in cols):
        return np.zeros(len(f), dtype=bool)
    sub = f[list(cols)].apply(pd.to_numeric, errors="coerce")
    return (sub.notna() & (sub > 1)).all(axis=1).to_numpy()


def _metrics(probs: np.ndarray, y: np.ndarray) -> dict[str, float]:
    return {"log_loss": log_loss(probs, y), "brier": brier(probs, y), "rps": rps(probs, y)}


def _season(d: pd.Timestamp) -> str:
    y = d.year if d.month >= 7 else d.year - 1
    return f"{y}/{str(y + 1)[2:]}"


def _ll_rows(probs: np.ndarray, y: np.ndarray) -> np.ndarray:
    return -np.log(np.clip(probs[np.arange(len(y)), y], EPS, 1.0))


def compare_references(f: pd.DataFrame, cfg: BacktestConfig) -> dict[str, Any]:
    """Modelo frente a cada referencia en las filas donde ESA referencia existe (con su n) y
    IC 95 % por partido de la diferencia de log loss (modelo − referencia; < 0 = modelo mejor)."""
    y = _outcome(f)
    model = f[["p_home", "p_draw", "p_away"]].to_numpy()
    out: dict[str, Any] = {}
    refs = dict(REFERENCES)
    variants = [(name, cols, "multiplicative") for name, cols in refs.items()]
    variants.append(("bet365_close_shin", REFERENCES["bet365_close"], "shin"))
    for name, cols, method in variants:
        ok = _valid(f, cols)
        if not ok.any():
            continue
        ref = _devig_rows(f[ok], cols, method)
        diff = _ll_rows(model[ok], y[ok]) - _ll_rows(ref, y[ok])
        lo, hi = bootstrap_mean_ci(diff, cfg.n_boot, cfg.seed)
        out[name] = {"label": "historical_reference", "n": int(ok.sum()), "devig": method,
                     "reference": _metrics(ref, y[ok]), "model_same_rows": _metrics(model[ok], y[ok]),
                     "log_loss_diff": float(diff.mean()), "log_loss_diff_ci95": [lo, hi]}
    return out


def _simulate(g: pd.DataFrame, model_probs: np.ndarray, open_cols: Sequence[str], close_cols: Sequence[str] | None,
              won: np.ndarray, threshold: float | None, cfg: BacktestConfig) -> dict[str, Any]:
    """1 unidad a cada opción con EV del modelo ≥ umbral (None = apostar a todo), a cuota previa.

    CLV = p_cierre_sin_margen · cuota_tomada − 1 (EV medido con el mercado de cierre).
    IC del ROI por bootstrap de PARTIDOS.
    """
    o = g[list(open_cols)].to_numpy(dtype=float)
    bet = np.ones_like(o, dtype=bool) if threshold is None else (model_probs * o - 1.0 >= threshold)
    out: dict[str, Any] = {"label": "simulated", "ev_threshold": threshold, "n_bets": int(bet.sum())}
    if bet.sum() == 0:
        return out | {"roi": None, "roi_ci95": None, "hit_rate": None, "avg_odds": None, "clv": None}
    profit_matrix = np.where(bet, np.where(won, o - 1.0, -1.0), 0.0)
    per_match_profit, per_match_stake = profit_matrix.sum(axis=1), bet.sum(axis=1).astype(float)
    keep = per_match_stake > 0
    lo, hi = bootstrap_roi(per_match_profit[keep], cfg.n_boot, cfg.seed, per_match_stake[keep])
    profit = profit_matrix[bet]
    out |= {"roi": float(profit.sum() / bet.sum()), "roi_ci95": [lo, hi], "hit_rate": float(won[bet].mean()),
            "avg_odds": float(o[bet].mean()), "profit_units": float(profit.sum())}
    out["clv"] = None
    if close_cols is not None:
        okc = _valid(g, close_cols)
        sel = bet & okc[:, None]
        if sel.any():
            pc = np.zeros_like(o)
            pc[okc] = _devig_rows(g[okc], close_cols)
            out["clv"] = float((pc * o - 1.0)[sel].mean())
            out["clv_n"] = int(sel.sum())
    cum = np.cumsum(profit)
    out["max_drawdown_units"] = float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max())
    return out


def evaluate(pred: Predictions, cfg: BacktestConfig, n_variants: int | None = None) -> dict[str, Any]:
    """Métricas en TODOS los partidos predichos, comparación por referencia con su propio n,
    desglose por temporada, calibración y apuestas simuladas."""
    f = pred.frame
    y = _outcome(f)
    model = f[["p_home", "p_draw", "p_away"]].to_numpy()
    hist = f.attrs.get("train_outcome_freq")
    if hist is None:
        raise ValueError("Faltan las frecuencias base del periodo de entrenamiento (usar run())")
    base = np.tile(np.asarray(hist, dtype=float), (len(y), 1))

    refs = compare_references(f, cfg)
    main_ref = "pinnacle_close" if "pinnacle_close" in refs else next(iter(refs), None)

    seasons = []
    close_ok = _valid(f, REFERENCES["bet365_close"])
    for season, idx in f.groupby(f["date"].map(_season)).indices.items():
        row: dict[str, Any] = {"season": season, "n": int(len(idx)), "model_log_loss": log_loss(model[idx], y[idx])}
        ok = idx[close_ok[idx]]
        if len(ok):
            row["bet365_close_log_loss"] = log_loss(_devig_rows(f.iloc[ok], REFERENCES["bet365_close"]), y[ok])
            row["n_bet365_close"] = int(len(ok))
        seasons.append(row)

    calib: dict[str, Any] = {"bins": "igual masa (10)"}
    if close_ok.any():
        mk = _devig_rows(f[close_ok], REFERENCES["bet365_close"])
        for k, o in enumerate(OUTCOMES):
            yk = (y[close_ok] == k).astype(float)
            calib[o] = {"model_ece": calibration_equal_mass(model[close_ok, k], yk),
                        "bet365_close_ece": calibration_equal_mass(mk[:, k], yk)}
        calib["n"] = int(close_ok.sum())

    sims_1x2: list[dict[str, Any]] = []
    ok_open = _valid(f, OPEN_1X2)
    if ok_open.any():
        g = f[ok_open]
        won = np.eye(3, dtype=bool)[y[ok_open]]
        close = CLOSE_1X2 if all(c in f.columns for c in CLOSE_1X2) else None
        sims_1x2 = [_simulate(g, model[ok_open], OPEN_1X2, close, won, None, cfg)]
        sims_1x2 += [_simulate(g, model[ok_open], OPEN_1X2, close, won, t, cfg) for t in cfg.ev_thresholds]

    ou: dict[str, Any] = {}
    ok_ou = _valid(f, OPEN_OU)
    if ok_ou.any():
        g = f[ok_ou]
        over = (g["hg"] + g["ag"] > 2.5).to_numpy()
        pm = np.column_stack([g["p_over25"], 1 - g["p_over25"]])
        yo = np.where(over, 0, 1)
        ou = {"n_matches": int(len(g)), "model": {"label": "simulated", "log_loss": log_loss(pm, yo), "brier": brier(pm, yo)}}
        okc = _valid(g, CLOSE_OU)
        if okc.any():
            ref = _devig_rows(g[okc], CLOSE_OU)
            diff = _ll_rows(pm[okc], yo[okc]) - _ll_rows(ref, yo[okc])
            ou["bet365_close"] = {"label": "historical_reference", "n": int(okc.sum()),
                                  "log_loss": log_loss(ref, yo[okc]), "model_same_rows_log_loss": log_loss(pm[okc], yo[okc]),
                                  "log_loss_diff_ci95": list(bootstrap_mean_ci(diff, cfg.n_boot, cfg.seed))}
        won_ou = np.column_stack([over, ~over])
        close = CLOSE_OU if all(c in g.columns for c in CLOSE_OU) else None
        ou["simulations"] = [_simulate(g, pm, OPEN_OU, close, won_ou, None, cfg)]
        ou["simulations"] += [_simulate(g, pm, OPEN_OU, close, won_ou, t, cfg) for t in cfg.ev_thresholds]

    nv = n_variants if n_variants is not None else len(cfg.ev_thresholds) * (2 if ou else 1)
    verdict, status = _verdict(refs, main_ref, sims_1x2, ou.get("simulations", []), nv)
    return {
        "config": {"xi": cfg.xi, "refit_days": cfg.refit_days, "min_train_matches": cfg.min_train_matches,
                   "ev_thresholds": list(cfg.ev_thresholds), "n_boot": cfg.n_boot, "seed": cfg.seed},
        "period": {"first": f["date"].min().date().isoformat(), "last": f["date"].max().date().isoformat()},
        "n_predicted": int(len(f)), "n_fits": pred.n_fits, "n_promoted_prior": pred.n_promoted_prior,
        "no_leakage": check_no_leakage(pred),
        "model_all": {"label": "simulated", **_metrics(model, y)},
        "base_rates": {"label": "historical_reference", **_metrics(base, y)},
        "references": refs, "main_reference": main_ref, "by_season": seasons,
        "calibration": calib, "simulations_1x2": sims_1x2, "over_under_25": ou,
        "n_variants_tested": nv, "model_status": status, "verdict": verdict,
        "disclaimer": "Resultados históricos simulados. No implican rentabilidad futura.",
    }


def _verdict(refs: dict[str, Any], main_ref: str | None, sims_1x2: list[dict[str, Any]],
             sims_ou: list[dict[str, Any]], n_variants: int) -> tuple[str, str]:
    parts, status = [], "not_validated"
    if main_ref:
        r = refs[main_ref]
        lo, hi = r["log_loss_diff_ci95"]
        parts.append(f"Log loss 1X2 del modelo {r['model_same_rows']['log_loss']:.4f} frente a "
                     f"{r['reference']['log_loss']:.4f} de {main_ref} en {r['n']} partidos "
                     f"(diferencia {r['log_loss_diff']:+.4f}, IC 95 % [{lo:+.4f}, {hi:+.4f}]).")
        if hi < 0:
            status = "beats_market"
            parts.append("El modelo es MEJOR que la referencia más exigente.")
        elif lo > 0:
            status = "worse_than_market"
            parts.append("El modelo es PEOR que el mercado: el 'valor' que detecte es probablemente error del modelo.")
        else:
            status = "inconclusive"
            parts.append("No se puede distinguir del mercado con estos datos.")
    candidates = [s for s in sims_1x2 + sims_ou if s.get("ev_threshold") is not None]
    positive = [s for s in candidates if s.get("roi_ci95") and s["roi_ci95"][0] > 0]
    if positive:
        parts.append(f"{len(positive)} de {n_variants} variantes tienen IC 95 % del ROI por encima de 0; "
                     "con tantas variantes puede ser azar: confirmar fuera de muestra.")
    else:
        parts.append(f"Ninguna de las {n_variants} variantes probadas tiene un IC 95 % del ROI por encima de 0: "
                     "no hay evidencia de rentabilidad.")
    return " ".join(parts), status


def run(df: pd.DataFrame, cfg: BacktestConfig, xi_grid: Sequence[float] | None = None,
        validation_until: pd.Timestamp | None = None) -> dict[str, Any]:
    """Backtest completo. Con ``xi_grid`` y ``validation_until`` elige xi en validación y
    evalúa SOLO desde ``validation_until`` (periodo de test no usado para elegir)."""
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    tuning = None
    start = None
    if xi_grid:
        if validation_until is None:
            raise ValueError("Para elegir xi hace falta validation_until (fin del periodo de validación)")
        tuning = tune_xi(df, cfg, xi_grid, validation_until)
        cfg = replace_xi(cfg, tuning["chosen_xi"])
        start = validation_until
    pred = walk_forward(df, cfg, start=start)
    y0 = _outcome(df[df["date"] < pred.frame["date"].min()])
    pred.frame.attrs["train_outcome_freq"] = [float((y0 == k).mean()) for k in range(3)]
    n_var = len(cfg.ev_thresholds) * 2 * (len(xi_grid) if xi_grid else 1)
    res = evaluate(pred, cfg, n_variants=n_var)
    res["xi_tuning"] = tuning
    return res
