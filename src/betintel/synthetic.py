"""Generador de datos SINTÉTICOS para demos y tests (nunca para análisis reales).

Simula una liga con parámetros conocidos, de modo que se puede comprobar que el ajuste
los recupera, y genera calendario y cuotas sintéticas con margen.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from betintel.models.dixon_coles import score_matrix
from betintel.models.markets import Leg, effective_prob

TZ = ZoneInfo("Europe/Madrid")


def true_params(n_teams: int = 20, seed: int = 7) -> dict[str, object]:
    rng = np.random.default_rng(seed)
    att = rng.normal(0, 0.3, n_teams)
    att -= att.mean()
    return {
        "teams": [f"Sintético {chr(65 + k)}" for k in range(n_teams)],
        "attack": att,
        "defence": rng.normal(0, 0.2, n_teams),
        "home": 0.25,
        "rho": -0.08,
    }


def simulate_history(params: dict[str, object], seasons: int = 3, start: date = date(2023, 8, 18),
                     seed: int = 11) -> pd.DataFrame:
    """Dobles vueltas por temporada; 1 jornada por semana."""
    rng = np.random.default_rng(seed)
    teams: list[str] = params["teams"]  # type: ignore[assignment]
    att, dfn = params["attack"], params["defence"]
    rows = []
    n = len(teams)
    pairs = [(h, a) for h in range(n) for a in range(n) if h != a]
    for s in range(seasons):
        order = rng.permutation(len(pairs))
        for k, idx in enumerate(order):
            h, a = pairs[idx]
            lam = float(np.exp(params["home"] + att[h] + dfn[a]))  # type: ignore[index,operator]
            mu = float(np.exp(att[a] + dfn[h]))  # type: ignore[index]
            m = score_matrix(lam, mu, params["rho"])  # type: ignore[arg-type]
            cell = rng.choice(m.size, p=m.ravel())
            hg, ag = divmod(int(cell), m.shape[1])
            d = start + timedelta(days=365 * s + 7 * (k // (n // 2)))
            rows.append({"date": pd.Timestamp(d), "division": "SYN", "home": teams[h], "away": teams[a],
                         "hg": hg, "ag": ag})
    return pd.DataFrame(rows).sort_values("date", kind="stable").reset_index(drop=True)


def write_inputs(params: dict[str, object], out_dir: Path, kickoff_day: date, n_matches: int = 10,
                 margin: float = 0.05, noise: float = 0.08, seed: int = 5,
                 retrieved_at: datetime | None = None) -> tuple[Path, Path]:
    """Escribe ``fixtures.csv`` y ``odds.csv`` sintéticos.

    Las cuotas = probabilidad real × ruido de ±``noise`` relativo, con ``margin`` de margen,
    para que existan diferencias (algunas a favor, la mayoría en contra) entre modelo y cuota.
    """
    rng = np.random.default_rng(seed)
    teams: list[str] = params["teams"]  # type: ignore[assignment]
    att, dfn = params["attack"], params["defence"]
    out_dir.mkdir(parents=True, exist_ok=True)
    order = rng.permutation(len(teams))
    retrieved = (retrieved_at or datetime.combine(kickoff_day, datetime.min.time(), TZ).replace(hour=10)).isoformat()
    fx_rows, odds_rows = [], []
    markets = [("match_result", None, ("home", "draw", "away")), ("total_goals", 2.5, ("over", "under")),
               ("btts", None, ("yes", "no")), ("double_chance", None, ("1X", "12", "X2"))]
    for k in range(min(n_matches, len(teams) // 2)):
        h, a = int(order[2 * k]), int(order[2 * k + 1])
        ev = f"SYN-{kickoff_day:%Y%m%d}-{k + 1:02d}"
        ko = datetime.combine(kickoff_day, datetime.min.time(), TZ).replace(hour=16 + k % 5)
        fx_rows.append({"event_id": ev, "competition": "Liga Sintética", "home": teams[h], "away": teams[a],
                        "kickoff": ko.isoformat(), "data_origin": "synthetic"})
        lam = float(np.exp(params["home"] + att[h] + dfn[a]))  # type: ignore[index,operator]
        mu = float(np.exp(att[a] + dfn[h]))  # type: ignore[index]
        m = score_matrix(lam, mu, params["rho"])  # type: ignore[arg-type]
        for market, line, picks in markets:
            probs = np.array([effective_prob(m, Leg(market, p, line), 2.0) for p in picks])
            noisy = probs * rng.uniform(1 - noise, 1 + noise, len(picks))
            book = noisy / noisy.sum() * (probs.sum() * (1 + margin))
            for p, q in zip(picks, book):
                odds_rows.append({"event_id": ev, "market": market, "line": "" if line is None else line, "pick": p,
                                  "odds": round(max(1.01, 1 / q), 2), "bookmaker": "synthetic-book",
                                  "retrieved_at": retrieved, "bet_builder_group": "", "bet_builder_odds": "",
                                  "data_origin": "synthetic"})
    fx_path, odds_path = out_dir / "fixtures.csv", out_dir / "odds.csv"
    for path, rows in ((fx_path, fx_rows), (odds_path, odds_rows)):
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return fx_path, odds_path


def add_market_odds(hist: pd.DataFrame, params: dict[str, object], seed: int = 3) -> pd.DataFrame:
    """Añade columnas de cuotas SINTÉTICAS con el formato de football-data.co.uk.

    Apertura de bet365: ruido 6 % y margen 5 %. Cierre de bet365: ruido 2 % y margen 4 %.
    Cierre de Pinnacle: ruido 1,5 % y margen 2,5 %. El cierre es más preciso que la apertura,
    como en mercados reales; sirve para comprobar que el backtest lo detecta.
    """
    rng = np.random.default_rng(seed)
    teams: list[str] = params["teams"]  # type: ignore[assignment]
    pos = {t: k for k, t in enumerate(teams)}
    att, dfn = params["attack"], params["defence"]
    specs = {"B365": (0.06, 0.05), "B365C": (0.02, 0.04), "PSC": (0.015, 0.025)}
    cols: dict[str, list[float]] = {}
    for _, r in hist.iterrows():
        h, a = pos[r["home"]], pos[r["away"]]
        lam = float(np.exp(params["home"] + att[h] + dfn[a]))  # type: ignore[index,operator]
        mu = float(np.exp(att[a] + dfn[h]))  # type: ignore[index]
        m = score_matrix(lam, mu, params["rho"])  # type: ignore[arg-type]
        p1x2 = np.array([np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()])
        over = effective_prob(m, Leg("total_goals", "over", 2.5), 2.0)
        pou = np.array([over, 1 - over])
        for prefix, (noise, margin) in specs.items():
            for probs, names in ((p1x2, ("H", "D", "A")), (pou, (">2.5", "<2.5"))):
                if prefix == "PSC" and len(names) == 2:
                    continue
                noisy = probs * rng.lognormal(0, noise, len(probs))
                book = noisy / noisy.sum() * (1 + margin)
                for n, q in zip(names, book):
                    key = ("PS" + "C" + n if prefix == "PSC" else prefix + n)
                    cols.setdefault(key, []).append(round(1 / q, 2))
    return hist.assign(**cols)
