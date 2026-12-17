"""Estrategia Pinnacle previo frente a bet365 previo: casos a mano y ausencia de fugas."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from betintel import sharp


def _frame(n_weeks: int = 1) -> pd.DataFrame:
    rows = []
    for w in range(n_weeks):
        d = pd.Timestamp("2024-01-06") + pd.Timedelta(days=7 * w)
        # Partido A: Pinnacle 2.00/3.60/4.00, bet365 local 2.20 → EV local según Pinnacle > 0. Gana el local.
        rows.append({"date": d, "hg": 2, "ag": 0, "PSH": 2.0, "PSD": 3.6, "PSA": 4.0,
                     "B365H": 2.2, "B365D": 3.4, "B365A": 3.8, "B365CH": 2.1, "B365CD": 3.5, "B365CA": 3.9,
                     "PSCH": 2.0, "PSCD": 3.6, "PSCA": 4.0})
        # Partido B: bet365 igual o peor que Pinnacle en todo → sin apuesta.
        rows.append({"date": d, "hg": 0, "ag": 0, "PSH": 2.5, "PSD": 3.2, "PSA": 3.0,
                     "B365H": 2.4, "B365D": 3.1, "B365A": 2.9, "B365CH": 2.4, "B365CD": 3.1, "B365CA": 2.9,
                     "PSCH": 2.5, "PSCD": 3.2, "PSCA": 3.0})
    return pd.DataFrame(rows)


def test_simulate_hand_case() -> None:
    f = _frame()
    s = sharp.simulate(f, "1x2", 0.0, "multiplicative", n_boot=50)
    # Pinnacle A: 1/2 + 1/3.6 + 1/4 = 1.02778 → p local = 0.5/1.02778 = 0.48649.
    # EV local en bet365 = 0.48649 · 2.2 − 1 = +0.0703; empate 0.27027·3.4−1 = −0.081; visitante 0.24324·3.8−1 = −0.0757.
    assert s["n_bets"] == 1
    assert s["roi"] == pytest.approx(1.2)          # gana a 2.20
    # CLV frente al cierre de bet365: 1/2.1+1/3.5+1/3.9 = 1.018315 → p = 0.467626 → 0.467626·2.2 − 1 = +0.02878.
    assert s["clv_bet365"] == pytest.approx(0.02878, abs=1e-4)
    # Frente al cierre de Pinnacle (= su previa): 0.48649 · 2.2 − 1 = +0.07027.
    assert s["clv_pinnacle"] == pytest.approx(0.07027, abs=1e-4)
    assert sharp.simulate(f, "1x2", 0.08, "multiplicative", n_boot=50)["n_bets"] == 0


def test_status_and_missing_columns() -> None:
    assert sharp.status_of({"roi_ci95": [0.01, 0.2]}) == "beats_market"
    assert sharp.status_of({"roi_ci95": [-0.2, -0.01]}) == "worse_than_market"
    assert sharp.status_of({"roi_ci95": [-0.1, 0.1]}) == "inconclusive"
    assert sharp.status_of({"roi_ci95": None}) == "not_validated"
    s = sharp.simulate(_frame(), "over_under_25", 0.0, "multiplicative")
    assert s["n_matches"] == 0 and s["n_bets"] == 0


def test_run_chooses_in_validation_only() -> None:
    f = _frame(30)
    until = pd.Timestamp("2024-04-01")
    res = sharp.run(f, until, thresholds=(0.0, 0.05), min_bets=5, n_boot=100)
    m = res["markets"]["1x2"]
    assert m["validation"]["chosen"]["threshold"] in (0.0, 0.05)
    assert res["validation_period"]["last"] < until.date().isoformat() <= res["test_period"]["first"]
    # Cada apuesta de validación y test: la del partido A, que siempre gana en este ejemplo.
    assert m["test"]["roi"] == pytest.approx(1.2)
    assert res["markets"]["over_under_25"]["status"] == "not_validated"
    assert res["quality_test"]["n"] == len(f[f["date"] >= until])
    with pytest.raises(ValueError):
        sharp.run(f, pd.Timestamp("2030-01-01"))


def test_decision_never_reads_closing_columns() -> None:
    f = _frame(4)
    a = sharp.simulate(f, "1x2", 0.0, "shin", n_boot=50)
    g = f.copy()
    for c in ("B365CH", "B365CD", "B365CA", "PSCH", "PSCD", "PSCA"):
        g[c] = np.nan
    b = sharp.simulate(g, "1x2", 0.0, "shin", n_boot=50)
    assert a["n_bets"] == b["n_bets"] and a["roi"] == b["roi"] and b["clv_bet365"] is None


def test_cli_backtest_sharp(tmp_path) -> None:
    from betintel.cli import main

    f = _frame(30)
    csv = tmp_path / "SP1_X.csv"
    out = f.assign(Date=f["date"].dt.strftime("%d/%m/%Y"), Div="SP1", HomeTeam="A", AwayTeam="B",
                   FTHG=f["hg"], FTAG=f["ag"]).drop(columns=["date", "hg", "ag"])
    out.to_csv(csv, index=False)
    rc = main(["backtest-sharp", "--csv", str(csv), "--validation-until", "2024-04-01", "--min-bets", "5",
               "--out", str(tmp_path / "s.json")])
    assert rc == 0
    md = (tmp_path / "s.md").read_text(encoding="utf-8")
    assert "SIMULADOS" in md and "TEST (elegida)" in md
