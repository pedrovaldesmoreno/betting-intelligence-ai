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

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

from betintel import odds as odds_mod
from betintel.models.blend import blend_probs, fit_weight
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
PLAUSIBLE_GOALS = (0.05, 6.0)  # goles esperados fuera de este rango = predicción extrema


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


def _block_sums(num: np.ndarray, den: np.ndarray, groups: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
    """Suma numerador y denominador por bloque (sin ``groups``, cada elemento es su bloque)."""
    if groups is None:
        return num, den
    _, inv = np.unique(groups, return_inverse=True)
    return np.bincount(inv, weights=num), np.bincount(inv, weights=den)


def _bootstrap_ratio(num: np.ndarray, den: np.ndarray, n_boot: int, seed: int,
                     groups: np.ndarray | None) -> tuple[float, float]:
    bn, bd = _block_sums(num, den, groups)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(bn), size=(n_boot, len(bn)))
    samples = bn[idx].sum(axis=1) / bd[idx].sum(axis=1)
    return float(np.quantile(samples, 0.025)), float(np.quantile(samples, 0.975))


def bootstrap_roi(profits: np.ndarray, n_boot: int = 2000, seed: int = 0,
                  stakes: np.ndarray | None = None, groups: np.ndarray | None = None) -> tuple[float, float]:
    """IC 95 % del ROI. Si se pasan ``stakes``, cada elemento es un PARTIDO (beneficio y
    stake totales del partido). Con ``groups`` (p. ej. semana) se remuestrean bloques enteros,
    lo que respeta la dependencia entre partidos de la misma jornada."""
    if len(profits) == 0:
        return (math.nan, math.nan)
    st = np.ones_like(profits) if stakes is None else stakes
    return _bootstrap_ratio(profits, st, n_boot, seed, groups)


def bootstrap_mean_ci(values: np.ndarray, n_boot: int = 2000, seed: int = 0,
                      groups: np.ndarray | None = None) -> tuple[float, float]:
    """IC 95 % de la media remuestreando partidos o, con ``groups``, bloques (semanas)."""
    return _bootstrap_ratio(values, np.ones_like(values, dtype=float), n_boot, seed, groups)


def week_blocks(dates: pd.Series) -> np.ndarray:
    """Bloque = semana ISO (año-semana) de cada partido."""
    iso = pd.to_datetime(dates).dt.isocalendar()
    return (iso["year"].astype(int) * 100 + iso["week"].astype(int)).to_numpy()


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
    l2: float = 0.0
    min_team_effective_matches: float = 3.0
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
    n_extreme: int = 0
    fit_log: list[dict[str, Any]] = field(default_factory=list)


def walk_forward(df: pd.DataFrame, cfg: BacktestConfig, start: pd.Timestamp | None = None,
                 end: pd.Timestamp | None = None) -> Predictions:
    """Predice cada partido de [start, end) con un modelo ajustado solo con partidos anteriores.

    Por defecto ``start`` es la fecha del partido nº ``min_train_matches``. Los equipos sin
    historial (ascendidos en su debut) o con menos de ``min_team_effective_matches`` partidos
    efectivos (ponderados por tiempo) usan ``promoted_prior`` y se marcan. Se cuentan las
    predicciones con goles esperados fuera de ``PLAUSIBLE_GOALS``.
    """
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    if len(df) <= cfg.min_train_matches:
        raise ValueError("No hay partidos para evaluar tras el periodo de entrenamiento mínimo")
    start = (start if start is not None else df.loc[cfg.min_train_matches, "date"]).normalize()
    end = end if end is not None else df["date"].max() + timedelta(days=1)
    rows: list[dict[str, Any]] = []
    fits, promoted, extreme, log = 0, 0, 0, []
    block_start = start
    while block_start < end:
        block_end = min(block_start + timedelta(days=cfg.refit_days), end)
        train = df[df["date"] < block_start]
        test = df[(df["date"] >= block_start) & (df["date"] < block_end)]
        if len(test):
            model = fit_dixon_coles(
                train["home"].tolist(), train["away"].tolist(), train["hg"].tolist(), train["ag"].tolist(),
                [d.date() for d in train["date"]], as_of=block_start.date(), xi=cfg.xi, l2=cfg.l2,
                estimate_uncertainty=False,
            )
            fits += 1
            log.append({"as_of": block_start.date().isoformat(), "n_train": len(train),
                        "last_train_date": train["date"].max().date().isoformat(), "n_test": len(test)})
            eff = model.meta["team_effective_matches"]
            thin = {t for t, e in eff.items() if e < cfg.min_team_effective_matches}
            for i, r in test.iterrows():
                prior = bool({r["home"], r["away"]} - set(model.teams)) or bool({r["home"], r["away"]} & thin)
                promoted += int(prior)
                lam, mu = model.expected_goals(r["home"], r["away"], allow_prior=True, force_prior=thin)
                is_extreme = not all(PLAUSIBLE_GOALS[0] <= g <= PLAUSIBLE_GOALS[1] for g in (lam, mu))
                extreme += int(is_extreme)
                m = model.predict_matrix(r["home"], r["away"], allow_prior=True, force_prior=thin)
                probs = [effective_prob(m, Leg("match_result", o), 2.0) for o in OUTCOMES]
                over = effective_prob(m, Leg("total_goals", "over", 2.5), 2.0)
                rows.append({"idx": i, "fit_as_of": block_start, "p_home": probs[0], "p_draw": probs[1],
                             "p_away": probs[2], "p_over25": over, "promoted_prior": prior,
                             "lam": lam, "mu": mu, "extreme": is_extreme})
        block_start = block_end
    if not rows:
        raise ValueError("No hay partidos en el periodo de evaluación")
    pred = pd.DataFrame(rows).set_index("idx")
    return Predictions(df.join(pred, how="inner"), fits, promoted, extreme, log)


def check_no_leakage(pred: Predictions) -> bool:
    """Cada predicción usa un modelo con corte ≤ día del partido, y cada ajuste usó solo
    partidos anteriores a su corte."""
    f = pred.frame
    ok_pred = bool((f["fit_as_of"] <= f["date"]).all())
    ok_fit = all(e["last_train_date"] < e["as_of"] for e in pred.fit_log)
    return ok_pred and ok_fit


def tune_params(df: pd.DataFrame, cfg: BacktestConfig, xi_grid: Sequence[float], l2_grid: Sequence[float],
                until: pd.Timestamp) -> tuple[dict[str, Any], pd.DataFrame]:
    """Elige (xi, l2) por log loss 1X2 en el periodo de VALIDACIÓN [min_train, until).

    Es una validación de origen móvil: cada partido de validación se predice con un modelo
    reajustado solo con lo anterior, a lo largo de todas las temporadas de validación.
    Devuelve también las predicciones de validación del par elegido (para el peso de la mezcla).
    """
    scores: dict[tuple[float, float], float] = {}
    extremes: dict[str, int] = {}
    frames: dict[tuple[float, float], pd.DataFrame] = {}
    for xi, l2 in itertools.product(xi_grid, l2_grid):
        f = walk_forward(df, replace(cfg, xi=xi, l2=l2), end=until).frame
        scores[(xi, l2)] = log_loss(f[["p_home", "p_draw", "p_away"]].to_numpy(), _outcome(f))
        extremes[f"xi={xi},l2={l2}"] = int(f["extreme"].sum())
        frames[(xi, l2)] = f
    best = min(scores, key=lambda k: scores[k])
    vf = frames[best]
    return ({"xi_grid": list(xi_grid), "l2_grid": list(l2_grid),
             "validation_log_loss": {f"xi={k[0]},l2={k[1]}": v for k, v in scores.items()},
             "chosen_xi": best[0], "chosen_l2": best[1], "validation_until": until.date().isoformat(),
             "validation_period": {"first": vf["date"].min().date().isoformat(),
                                   "last": vf["date"].max().date().isoformat()},
             "n_validation": int(len(vf)), "n_extreme_predictions": extremes}, vf)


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
    variants.append(("pinnacle_close_shin", REFERENCES["pinnacle_close"], "shin"))
    weeks = week_blocks(f["date"])
    for name, cols, method in variants:
        ok = _valid(f, cols)
        if not ok.any():
            continue
        ref = _devig_rows(f[ok], cols, method)
        diff = _ll_rows(model[ok], y[ok]) - _ll_rows(ref, y[ok])
        lo, hi = bootstrap_mean_ci(diff, cfg.n_boot, cfg.seed, weeks[ok])
        out[name] = {"label": "historical_reference", "n": int(ok.sum()), "devig": method,
                     "reference": _metrics(ref, y[ok]), "model_same_rows": _metrics(model[ok], y[ok]),
                     "log_loss_diff": float(diff.mean()), "log_loss_diff_ci95": [lo, hi],
                     "bootstrap": "bloques semanales"}
    return out


def same_rows_comparison(f: pd.DataFrame) -> dict[str, Any] | None:
    """Modelo, bet365 y Pinnacle (cierre) en EXACTAMENTE las mismas filas."""
    ok = _valid(f, REFERENCES["bet365_close"]) & _valid(f, REFERENCES["pinnacle_close"])
    if not ok.any():
        return None
    y = _outcome(f[ok])
    model = f.loc[ok, ["p_home", "p_draw", "p_away"]].to_numpy()
    return {"n": int(ok.sum()), "model_log_loss": log_loss(model, y),
            "bet365_close_log_loss": log_loss(_devig_rows(f[ok], REFERENCES["bet365_close"]), y),
            "pinnacle_close_log_loss": log_loss(_devig_rows(f[ok], REFERENCES["pinnacle_close"]), y)}


def _simulate(g: pd.DataFrame, model_probs: np.ndarray, open_cols: Sequence[str], close_cols: Sequence[str] | None,
              won: np.ndarray, threshold: float | None, cfg: BacktestConfig) -> dict[str, Any]:
    """1 unidad a cada opción con EV del modelo ≥ umbral (None = apostar a todo), a cuota previa.

    CLV = p_cierre_sin_margen · cuota_tomada − 1 (EV medido con el mercado de cierre).
    IC del ROI por bootstrap de bloques semanales de partidos.
    """
    o = g[list(open_cols)].to_numpy(dtype=float)
    bet = np.ones_like(o, dtype=bool) if threshold is None else (model_probs * o - 1.0 >= threshold)
    out: dict[str, Any] = {"label": "simulated", "ev_threshold": threshold, "n_bets": int(bet.sum())}
    if bet.sum() == 0:
        return out | {"roi": None, "roi_ci95": None, "hit_rate": None, "avg_odds": None, "clv": None}
    profit_matrix = np.where(bet, np.where(won, o - 1.0, -1.0), 0.0)
    per_match_profit, per_match_stake = profit_matrix.sum(axis=1), bet.sum(axis=1).astype(float)
    keep = per_match_stake > 0
    lo, hi = bootstrap_roi(per_match_profit[keep], cfg.n_boot, cfg.seed, per_match_stake[keep],
                           week_blocks(g["date"])[keep])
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


def evaluate(pred: Predictions, cfg: BacktestConfig, n_variants: int | None = None,
             input_reference: str | None = None) -> dict[str, Any]:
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
    pin_ok = _valid(f, REFERENCES["pinnacle_close"])
    for season, idx in f.groupby(f["date"].map(_season)).indices.items():
        row: dict[str, Any] = {"season": season, "n": int(len(idx)), "model_log_loss": log_loss(model[idx], y[idx])}
        ok = idx[close_ok[idx]]
        if len(ok):
            row["bet365_close_log_loss"] = log_loss(_devig_rows(f.iloc[ok], REFERENCES["bet365_close"]), y[ok])
            row["n_bet365_close"] = int(len(ok))
        row["n_pinnacle_close"] = int(pin_ok[idx].sum())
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
                                  "log_loss_diff": float(diff.mean()),
                                  "log_loss_diff_ci95": list(bootstrap_mean_ci(diff, cfg.n_boot, cfg.seed,
                                                                               week_blocks(g["date"])[okc]))}
        won_ou = np.column_stack([over, ~over])
        close = CLOSE_OU if all(c in g.columns for c in CLOSE_OU) else None
        ou["simulations"] = [_simulate(g, pm, OPEN_OU, close, won_ou, None, cfg)]
        ou["simulations"] += [_simulate(g, pm, OPEN_OU, close, won_ou, t, cfg) for t in cfg.ev_thresholds]

    nv = n_variants if n_variants is not None else len(cfg.ev_thresholds) * (2 if ou else 1)
    verdict, status, market_status = _verdict(refs, main_ref, sims_1x2, ou, nv, input_reference)
    return {
        "config": {"xi": cfg.xi, "l2": cfg.l2, "refit_days": cfg.refit_days, "min_train_matches": cfg.min_train_matches,
                   "ev_thresholds": list(cfg.ev_thresholds), "n_boot": cfg.n_boot, "seed": cfg.seed},
        "period": {"first": f["date"].min().date().isoformat(), "last": f["date"].max().date().isoformat()},
        "n_predicted": int(len(f)), "n_fits": pred.n_fits, "n_promoted_prior": pred.n_promoted_prior,
        "n_extreme_predictions": pred.n_extreme,
        "no_leakage": check_no_leakage(pred),
        "model_all": {"label": "simulated", **_metrics(model, y)},
        "base_rates": {"label": "historical_reference", **_metrics(base, y)},
        "references": refs, "main_reference": main_ref, "same_rows": same_rows_comparison(f),
        "by_season": seasons,
        "calibration": calib, "simulations_1x2": sims_1x2, "over_under_25": ou,
        "n_variants_tested": nv, "model_status": status, "market_status": market_status, "verdict": verdict,
        "disclaimer": "Resultados históricos simulados. No implican rentabilidad futura.",
    }


def _ci_status(lo: float, hi: float) -> str:
    return "beats_market" if hi < 0 else "worse_than_market" if lo > 0 else "inconclusive"


def combine_status(statuses: Sequence[str]) -> str:
    """Estado global: supera al mercado solo si supera en TODOS los mercados evaluados."""
    if not statuses or "not_validated" in statuses:
        return "not_validated"
    if "worse_than_market" in statuses:
        return "worse_than_market"
    return "beats_market" if all(s == "beats_market" for s in statuses) else "inconclusive"


def _verdict(refs: dict[str, Any], main_ref: str | None, sims_1x2: list[dict[str, Any]],
             ou: dict[str, Any], n_variants: int, input_reference: str | None = None) -> tuple[str, str, dict[str, str]]:
    parts: list[str] = []
    market_status: dict[str, str] = {"1x2": "not_validated"}
    if main_ref:
        r = refs[main_ref]
        lo, hi = r["log_loss_diff_ci95"]
        parts.append(f"Log loss 1X2 del modelo {r['model_same_rows']['log_loss']:.4f} frente a "
                     f"{r['reference']['log_loss']:.4f} de {main_ref} en {r['n']} partidos "
                     f"(diferencia {r['log_loss_diff']:+.4f}, IC 95 % [{lo:+.4f}, {hi:+.4f}]).")
        market_status["1x2"] = _ci_status(lo, hi)
    if ou.get("bet365_close"):
        r = ou["bet365_close"]
        lo, hi = r["log_loss_diff_ci95"]
        parts.append(f"Over/Under 2,5: {r['model_same_rows_log_loss']:.4f} frente a {r['log_loss']:.4f} del cierre "
                     f"de bet365 (IC 95 % de la diferencia [{lo:+.4f}, {hi:+.4f}]).")
        market_status["over_under_25"] = _ci_status(lo, hi)
    if input_reference and input_reference in refs:
        # Una mezcla con el mercado debe además mejorar su propia entrada; si no, no aporta nada.
        r = refs[input_reference]
        lo, hi = r["log_loss_diff_ci95"]
        parts.append(f"Frente a su propia entrada ({input_reference}): diferencia {r['log_loss_diff']:+.5f} "
                     f"(IC 95 % [{lo:+.5f}, {hi:+.5f}]).")
        market_status["1x2_vs_input"] = _ci_status(lo, hi)
    status = combine_status(list(market_status.values()))
    parts.append({"beats_market": "Supera al mercado en todos los mercados evaluados.",
                  "worse_than_market": "Es PEOR que el mercado en al menos un mercado: el 'valor' que detecte es "
                                       "probablemente error del modelo.",
                  "inconclusive": "No se puede distinguir del mercado con estos datos.",
                  "not_validated": "Sin referencia de mercado suficiente para validar."}[status])
    sims_ou: list[dict[str, Any]] = ou.get("simulations", [])
    candidates = [s for s in sims_1x2 + sims_ou if s.get("ev_threshold") is not None]
    positive = [s for s in candidates if s.get("roi_ci95") and s["roi_ci95"][0] > 0]
    if positive:
        parts.append(f"{len(positive)} de {n_variants} variantes simuladas tienen IC 95 % del ROI por encima de 0; "
                     "con tantas variantes puede ser azar: confirmar fuera de muestra.")
    else:
        parts.append(f"Ninguna de las {n_variants} variantes de apuesta simuladas tiene un IC 95 % del ROI por encima de 0: "
                     "no hay evidencia de rentabilidad.")
    return " ".join(parts), status, market_status


def _blend_frame(f: pd.DataFrame, w_1x2: float, w_ou: float) -> pd.DataFrame:
    """Sustituye las probabilidades del modelo por la mezcla con la cuota de APERTURA de bet365
    (la disponible al decidir). Solo filas con cuotas de apertura 1X2 y O/U válidas."""
    ok = _valid(f, OPEN_1X2) & _valid(f, OPEN_OU)
    g = f[ok].copy()
    g.attrs = dict(f.attrs)
    pm = g[["p_home", "p_draw", "p_away"]].to_numpy()
    pb = blend_probs(pm, _devig_rows(g, OPEN_1X2), w_1x2)
    g["p_home"], g["p_draw"], g["p_away"] = pb[:, 0], pb[:, 1], pb[:, 2]
    po = np.column_stack([g["p_over25"], 1 - g["p_over25"]])
    g["p_over25"] = blend_probs(po, _devig_rows(g, OPEN_OU), w_ou)[:, 0]
    return g


def fit_blend_weights(vf: pd.DataFrame) -> dict[str, Any]:
    """Pesos de la mezcla elegidos con las predicciones de VALIDACIÓN."""
    ok = _valid(vf, OPEN_1X2) & _valid(vf, OPEN_OU)
    g = vf[ok]
    if not len(g):
        raise ValueError("Sin cuotas de apertura en validación para elegir el peso de la mezcla")
    y = _outcome(g)
    w1 = fit_weight(g[["p_home", "p_draw", "p_away"]].to_numpy(), _devig_rows(g, OPEN_1X2), y)
    yo = np.where(g["hg"] + g["ag"] > 2.5, 0, 1)
    wo = fit_weight(np.column_stack([g["p_over25"], 1 - g["p_over25"]]), _devig_rows(g, OPEN_OU), yo)
    return {"w_1x2": w1, "w_over_under_25": wo, "n_validation": int(len(g)),
            "market_input": "bet365 apertura sin margen (multiplicativo)"}


def run(df: pd.DataFrame, cfg: BacktestConfig, xi_grid: Sequence[float] | None = None,
        validation_until: pd.Timestamp | None = None, l2_grid: Sequence[float] | None = None,
        blend: bool = False) -> dict[str, Any]:
    """Backtest completo.

    Con ``xi_grid``/``l2_grid`` y ``validation_until`` elige (xi, l2) en validación y evalúa
    SOLO desde ``validation_until``. Con ``blend`` evalúa además la mezcla con la cuota de
    apertura, con pesos elegidos también en validación (requiere ``validation_until``).
    """
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    tuning, vf, start = None, None, None
    if xi_grid or l2_grid or blend:
        if validation_until is None:
            raise ValueError("Para elegir parámetros hace falta validation_until (fin del periodo de validación)")
        tuning, vf = tune_params(df, cfg, xi_grid or [cfg.xi], l2_grid or [cfg.l2], validation_until)
        cfg = replace(cfg, xi=tuning["chosen_xi"], l2=tuning["chosen_l2"])
        start = validation_until
    pred = walk_forward(df, cfg, start=start)
    y0 = _outcome(df[df["date"] < pred.frame["date"].min()])
    pred.frame.attrs["train_outcome_freq"] = [float((y0 == k).mean()) for k in range(3)]
    n_combos = len(xi_grid or [cfg.xi]) * len(l2_grid or [cfg.l2])
    n_var = len(cfg.ev_thresholds) * 2  # umbrales × mercados simulados en test por modelo evaluado
    res = evaluate(pred, cfg, n_variants=n_var)
    res["tuning"] = tuning
    res["n_param_combinations_validated"] = n_combos
    res["model"] = "dixon_coles"
    if blend:
        assert vf is not None
        weights = fit_blend_weights(vf)
        bpred = Predictions(_blend_frame(pred.frame, weights["w_1x2"], weights["w_over_under_25"]),
                            pred.n_fits, pred.n_promoted_prior, pred.n_extreme, pred.fit_log)
        res["blend"] = evaluate(bpred, cfg, n_variants=n_var, input_reference="bet365_open") | {"model": "dixon_coles+market_blend",
                                                                 "weights": weights}
    return res
