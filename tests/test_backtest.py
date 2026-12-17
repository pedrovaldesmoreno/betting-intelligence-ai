"""Backtesting: métricas a mano, ausencia de fugas y comparación con el mercado."""

from __future__ import annotations

import math

import numpy as np
import pytest

from betintel import backtest, synthetic


def test_metrics_hand_cases() -> None:
    probs = np.array([[0.5, 0.3, 0.2], [0.2, 0.3, 0.5]])
    y = np.array([0, 1])
    assert backtest.log_loss(probs, y) == pytest.approx(-(math.log(0.5) + math.log(0.3)) / 2)
    # Brier: (0.25+0.09+0.04) y (0.04+0.49+0.25)
    assert backtest.brier(probs, y) == pytest.approx((0.38 + 0.78) / 2)
    # RPS fila 1: cum p=(.5,.8) cum y=(1,1) → (.25+.04)/2 ; fila 2: cum p=(.2,.5) cum y=(0,1) → (.04+.25)/2
    assert backtest.rps(probs, y) == pytest.approx((0.145 + 0.145) / 2)


def test_perfect_forecast_scores() -> None:
    probs = np.eye(3)
    y = np.array([0, 1, 2])
    assert backtest.brier(probs, y) == pytest.approx(0.0)
    assert backtest.rps(probs, y) == pytest.approx(0.0)


def test_calibration_and_bootstrap() -> None:
    p = np.array([0.1, 0.1, 0.9, 0.9])
    y = np.array([0.0, 0.0, 1.0, 1.0])
    rows, ece = backtest.calibration_table(p, y)
    assert ece == pytest.approx(0.1)
    assert sum(r["n"] for r in rows) == 4
    lo, hi = backtest.bootstrap_roi(np.array([1.0, -1.0] * 50), n_boot=500)
    assert lo < 0 < hi
    assert all(math.isnan(x) for x in backtest.bootstrap_roi(np.array([])))


@pytest.fixture(scope="module")
def result():
    params = synthetic.true_params()
    hist = synthetic.add_market_odds(synthetic.simulate_history(params, seasons=3), params)
    cfg = backtest.BacktestConfig(min_train_matches=380, refit_days=14, n_boot=300)
    pred = backtest.walk_forward(hist, cfg)
    return hist, pred, backtest.run(hist, cfg)


def test_walk_forward_has_no_leakage(result) -> None:
    hist, pred, res = result
    assert res["no_leakage"] is True
    assert backtest.check_no_leakage(pred)
    assert (pred.frame["fit_as_of"] <= pred.frame["date"]).all()
    for fit in pred.fit_log:
        assert fit["last_train_date"] < fit["as_of"]


def test_leakage_detector_catches_future_fit(result) -> None:
    _, pred, _ = result
    bad = backtest.Predictions(pred.frame.assign(fit_as_of=pred.frame["date"] + np.timedelta64(1, "D")),
                               pred.n_fits, 0, pred.fit_log)
    assert not backtest.check_no_leakage(bad)


def test_same_matches_for_model_and_references(result) -> None:
    _, _, res = result
    assert res["n_compared"] == res["n_predicted"] == 760
    for v in res["metrics_1x2"].values():
        assert set(v) >= {"label", "log_loss", "brier", "rps"}


def test_closing_market_beats_model_and_verdict_says_so(result) -> None:
    """Con un mercado de cierre casi perfecto, el backtest debe reconocer que el modelo no lo supera."""
    _, _, res = result
    m = res["metrics_1x2"]
    assert m["bet365_close"]["log_loss"] < m["model_1x2"]["log_loss"] < m["base_rates"]["log_loss"]
    assert res["model_beats_best_reference"] is False
    assert "NO supera" in res["verdict"]


def test_simulations_are_labelled_and_counted(result) -> None:
    _, _, res = result
    assert res["n_variants_tested"] == 8
    for s in res["simulations_1x2"] + res["over_under_25"]["simulations"]:
        assert s["label"] == "simulated"
        if s["n_bets"]:
            assert s["roi_ci95"][0] <= s["roi"] <= s["roi_ci95"][1]
    n_bets = [s["n_bets"] for s in res["simulations_1x2"]]
    assert n_bets == sorted(n_bets, reverse=True)  # umbral más alto → menos apuestas


def test_requires_enough_data() -> None:
    params = synthetic.true_params()
    hist = synthetic.simulate_history(params, seasons=1)
    with pytest.raises(ValueError):
        backtest.walk_forward(hist, backtest.BacktestConfig(min_train_matches=len(hist)))


def test_cli_backtest(tmp_path, capsys) -> None:
    from betintel.cli import main

    params = synthetic.true_params()
    hist = synthetic.add_market_odds(synthetic.simulate_history(params, seasons=2), params)
    csv_path = tmp_path / "SYN.csv"
    out = hist.assign(Date=hist["date"].dt.strftime("%d/%m/%Y"), Div="SYN", HomeTeam=hist["home"],
                      AwayTeam=hist["away"], FTHG=hist["hg"], FTAG=hist["ag"])
    keep = ["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"] + [c for c in hist.columns if c.startswith(("B365", "PS"))]
    out[keep].to_csv(csv_path, index=False)
    rc = main(["backtest", "--csv", str(csv_path), "--refit-days", "28", "--out", str(tmp_path / "bt.json")])
    assert rc == 0
    md = (tmp_path / "bt.md").read_text(encoding="utf-8")
    assert "SIMULADOS" in md and "Veredicto" in md
