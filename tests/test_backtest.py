"""Backtesting: métricas a mano, ausencia de fugas y comparación con el mercado."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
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


def test_bootstrap_by_match_and_equal_mass_ece() -> None:
    profits = np.array([2.0, -2.0, 1.0, -1.0])
    stakes = np.array([2.0, 2.0, 1.0, 1.0])
    lo, hi = backtest.bootstrap_roi(profits, 500, 0, stakes)
    assert lo <= 0 <= hi
    p = np.array([0.2] * 5 + [0.8] * 5)
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1, 1, 0], dtype=float)
    assert backtest.calibration_equal_mass(p, y, bins=2) == pytest.approx(0.0)


@pytest.fixture(scope="module")
def world():
    params = synthetic.true_params()
    hist = synthetic.add_market_odds(synthetic.simulate_history(params, seasons=3), params)
    return hist


@pytest.fixture(scope="module")
def result(world):
    cfg = backtest.BacktestConfig(min_train_matches=380, refit_days=14, n_boot=300)
    pred = backtest.walk_forward(world, cfg)
    return world, pred, backtest.run(world, cfg)


def test_walk_forward_has_no_leakage(result) -> None:
    _, pred, res = result
    assert res["no_leakage"] is True
    assert (pred.frame["fit_as_of"] <= pred.frame["date"]).all()
    for fit in pred.fit_log:
        assert fit["last_train_date"] < fit["as_of"]


def test_leakage_detector_catches_future_fit(result) -> None:
    _, pred, _ = result
    bad = backtest.Predictions(pred.frame.assign(fit_as_of=pred.frame["date"] + np.timedelta64(1, "D")),
                               pred.n_fits, 0, pred.fit_log)
    assert not backtest.check_no_leakage(bad)


def test_every_match_is_predicted_and_each_reference_has_its_n(result) -> None:
    _, _, res = result
    assert res["n_predicted"] == 760
    for v in res["references"].values():
        assert v["n"] <= res["n_predicted"]
        assert v["log_loss_diff"] == pytest.approx(v["model_same_rows"]["log_loss"] - v["reference"]["log_loss"])
    assert {"bet365_close", "pinnacle_close", "bet365_open", "bet365_close_shin"} <= set(res["references"])
    assert sum(s["n"] for s in res["by_season"]) == res["n_predicted"]


def test_reference_rows_handle_missing_odds(world) -> None:
    hist = world.copy()
    hist.loc[hist.index[-100:], ["PSCH", "PSCD", "PSCA"]] = np.nan
    res = backtest.run(hist, backtest.BacktestConfig(min_train_matches=380, refit_days=28, n_boot=200))
    assert res["references"]["pinnacle_close"]["n"] == res["n_predicted"] - 100
    assert res["references"]["bet365_close"]["n"] == res["n_predicted"]


def test_closing_market_beats_model_and_status_says_so(result) -> None:
    _, _, res = result
    ref = res["references"]["bet365_close"]
    assert ref["reference"]["log_loss"] < ref["model_same_rows"]["log_loss"] < res["base_rates"]["log_loss"]
    assert res["model_status"] in {"worse_than_market", "inconclusive"}
    assert res["model_status"] != "beats_market"


def test_simulations_include_bet_all_baseline_and_devig_clv(result) -> None:
    _, _, res = result
    sims = res["simulations_1x2"]
    assert sims[0]["ev_threshold"] is None and sims[0]["n_bets"] == 3 * res["n_predicted"]
    for s in sims + res["over_under_25"]["simulations"]:
        assert s["label"] == "simulated"
        if s["n_bets"]:
            assert s["roi_ci95"][0] <= s["roi"] <= s["roi_ci95"][1]
            assert -1 < s["clv"] < 1
    n_bets = [s["n_bets"] for s in sims[1:]]
    assert n_bets == sorted(n_bets, reverse=True)


def test_tuning_uses_only_validation_period(world) -> None:
    cfg = backtest.BacktestConfig(min_train_matches=380, refit_days=28, n_boot=200)
    until = world["date"].iloc[760]
    res = backtest.run(world, cfg, xi_grid=[0.0, 0.004], l2_grid=[0.0, 5.0], validation_until=until)
    t = res["tuning"]
    assert t["chosen_xi"] in (0.0, 0.004) and t["chosen_l2"] in (0.0, 5.0)
    assert len(t["validation_log_loss"]) == 4
    assert (res["config"]["xi"], res["config"]["l2"]) == (t["chosen_xi"], t["chosen_l2"])
    assert t["validation_period"]["last"] < until.date().isoformat() <= res["period"]["first"]
    assert res["n_variants_tested"] == 2 * len(cfg.ev_thresholds)
    assert res["n_param_combinations_validated"] == 4
    assert set(t["n_extreme_predictions"]) == set(t["validation_log_loss"])
    with pytest.raises(ValueError):
        backtest.run(world, cfg, xi_grid=[0.0])


def test_blend_is_tuned_in_validation_and_evaluated_on_test(world) -> None:
    cfg = backtest.BacktestConfig(min_train_matches=380, refit_days=28, n_boot=200)
    until = world["date"].iloc[760]
    res = backtest.run(world, cfg, validation_until=until, blend=True)
    b = res["blend"]
    assert b["model"] == "dixon_coles+market_blend"
    assert 0.0 <= b["weights"]["w_1x2"] <= 1.0 and 0.0 <= b["weights"]["w_over_under_25"] <= 1.0
    assert b["weights"]["n_validation"] == res["tuning"]["n_validation"]
    assert b["period"] == res["period"]
    # En el mundo sintético el modelo conoce la estructura real, así que aporta algo a la apertura.
    assert b["references"]["bet365_open"]["model_same_rows"]["log_loss"] <= \
        res["references"]["bet365_open"]["model_same_rows"]["log_loss"] + 0.01
    assert "1x2_vs_input" in b["market_status"] and "1x2_vs_input" not in res["market_status"]
    assert "propia entrada" in b["verdict"]


def test_block_bootstrap_hand_cases() -> None:
    v = np.array([1.0, 1.0, -1.0, -1.0])
    lo, hi = backtest.bootstrap_mean_ci(v, 400, 0, groups=np.array([1, 1, 2, 2]))
    # Dos bloques con medias +1 y −1: el remuestreo solo puede dar −1, 0 o +1.
    assert lo == pytest.approx(-1.0) and hi == pytest.approx(1.0)
    assert backtest.bootstrap_mean_ci(np.array([0.5, 0.5]), 100, 0, groups=np.array([7, 9])) == (0.5, 0.5)
    weeks = backtest.week_blocks(pd.Series(pd.to_datetime(["2024-01-01", "2024-01-07", "2024-01-08"])))
    assert list(weeks) == [202401, 202401, 202402]


def test_combined_status_requires_every_market() -> None:
    assert backtest.combine_status(["beats_market", "beats_market"]) == "beats_market"
    assert backtest.combine_status(["beats_market", "inconclusive"]) == "inconclusive"
    assert backtest.combine_status(["beats_market", "worse_than_market"]) == "worse_than_market"
    assert backtest.combine_status(["not_validated"]) == "not_validated"


def test_same_rows_and_pinnacle_shin(result) -> None:
    _, _, res = result
    sr = res["same_rows"]
    assert sr["n"] == res["references"]["pinnacle_close"]["n"]
    assert "pinnacle_close_shin" in res["references"]
    assert set(res["market_status"]) == {"1x2", "over_under_25"}
    assert all("n_pinnacle_close" in s for s in res["by_season"])


def test_promoted_team_uses_prior(world) -> None:
    hist = world.copy()
    late = hist.index[-5:]
    hist.loc[late, "home"] = "Recién Ascendido"
    pred = backtest.walk_forward(hist, backtest.BacktestConfig(min_train_matches=380, refit_days=28))
    assert pred.n_promoted_prior >= 1
    row = pred.frame[pred.frame["promoted_prior"]].iloc[0]
    assert row["p_home"] + row["p_draw"] + row["p_away"] == pytest.approx(1.0)


def test_requires_enough_data() -> None:
    params = synthetic.true_params()
    hist = synthetic.simulate_history(params, seasons=1)
    with pytest.raises(ValueError):
        backtest.walk_forward(hist, backtest.BacktestConfig(min_train_matches=len(hist)))


def test_cli_backtest(tmp_path) -> None:
    import json

    from betintel.cli import main

    params = synthetic.true_params()
    hist = synthetic.add_market_odds(synthetic.simulate_history(params, seasons=2), params)
    csv_path = tmp_path / "SYN.csv"
    out = hist.assign(Date=hist["date"].dt.strftime("%d/%m/%Y"), Div="SYN", HomeTeam=hist["home"],
                      AwayTeam=hist["away"], FTHG=hist["hg"], FTAG=hist["ag"])
    keep = ["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"] + [c for c in hist.columns if c.startswith(("B365", "PS"))]
    out[keep].to_csv(csv_path, index=False)
    status = tmp_path / "status.json"
    rc = main(["backtest", "--csv", str(csv_path), "--refit-days", "28", "--out", str(tmp_path / "bt.json"),
               "--save-status", str(status)])
    assert rc == 0
    md = (tmp_path / "bt.md").read_text(encoding="utf-8")
    assert "SIMULADOS" in md and "Veredicto" in md and "Por temporada" in md
    assert json.loads(status.read_text(encoding="utf-8"))["status"] in {"worse_than_market", "inconclusive", "beats_market"}


def test_cli_backtest_with_tuning_and_blend(tmp_path) -> None:
    import json

    from betintel.cli import main

    params = synthetic.true_params()
    hist = synthetic.add_market_odds(synthetic.simulate_history(params, seasons=3), params)
    csv_path = tmp_path / "SYN.csv"
    out = hist.assign(Date=hist["date"].dt.strftime("%d/%m/%Y"), Div="SYN", HomeTeam=hist["home"],
                      AwayTeam=hist["away"], FTHG=hist["hg"], FTAG=hist["ag"])
    keep = ["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"] + [c for c in hist.columns if c.startswith(("B365", "PS"))]
    out[keep].to_csv(csv_path, index=False)
    until = hist["date"].iloc[760].date().isoformat()
    status = tmp_path / "status.json"
    rc = main(["backtest", "--csv", str(csv_path), "--refit-days", "28", "--l2-grid", "0", "5",
               "--validation-until", until, "--blend", "--out", str(tmp_path / "bt.json"), "--save-status", str(status)])
    assert rc == 0
    md = (tmp_path / "bt.md").read_text(encoding="utf-8")
    assert "Mezcla modelo + apertura" in md and "l2=" in md and "Mismas filas" in md
    st = json.loads(status.read_text(encoding="utf-8"))
    assert st["l2"] in (0.0, 5.0) and st["blend_evaluation"]["model"] == "dixon_coles+market_blend"
    assert st["blend_evaluation"]["used_by_gate"] is False and "status" not in st["blend_evaluation"]
    assert st["validation"]["n_validation"] > 0 and st["validation"]["l2_grid"] == [0.0, 5.0]
    assert set(st["market_status"]) == {"1x2", "over_under_25"}


def test_thin_history_team_uses_prior_and_extremes_are_counted(world) -> None:
    hist = world.copy()
    # Un equipo nuevo con solo 2 partidos previos (< 3 efectivos) usa el prior en vez de sus parámetros.
    first_test = hist.index[400]
    hist.loc[hist.index[395:397], "home"] = "Casi Nuevo"
    hist.loc[first_test, "home"] = "Casi Nuevo"
    cfg = backtest.BacktestConfig(min_train_matches=380, refit_days=28)
    pred = backtest.walk_forward(hist, cfg)
    row = pred.frame.loc[first_test]
    assert bool(row["promoted_prior"])
    assert 0.05 <= row["lam"] <= 6.0 and not bool(row["extreme"])
    assert pred.n_extreme == int(pred.frame["extreme"].sum())
