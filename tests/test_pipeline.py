"""Pipeline completo con DATOS SINTÉTICOS."""

from __future__ import annotations

import csv
import json
from datetime import timedelta

import pytest

from betintel import qa, risk
from betintel.data.inputs import MatchContext, read_fixtures, read_odds
from betintel.domain import AnalysisRequest
from betintel.models.markets import Leg, effective_prob, joint_effective_prob
from betintel.pipeline import analyze
from betintel.schema import load_schema, validate


def _req(**over) -> AnalysisRequest:
    base = {
        "sport": "football", "date_range": {"preset": "today", "timezone": "Europe/Madrid"},
        "n_selections": 2, "odds": {"min": 1.5, "max": 8.0, "target": 3.0}, "risk_profile": "high",
        "markets_allowed": ["match_result", "double_chance", "total_goals", "btts"],
        "budget": {"bankroll": 500, "max_stake_per_bet": 10}, "data_origin": "synthetic",
    }
    base.update(over)
    return AnalysisRequest.model_validate(base)


def _run(world, req: AnalysisRequest, odds_path=None, context=None, now=None):
    return analyze(req, world["model"], read_fixtures(world["fixtures"]), read_odds(odds_path or world["odds"]),
                   context, now=now or world["now"], n_samples=120)


def test_report_is_schema_valid_and_audited(synthetic_world) -> None:
    rep = _run(synthetic_world, _req()).to_json_dict()
    assert validate(rep, load_schema("analysis_report")) == []
    assert rep["qa"]["status"] in {"approved", "approved_with_warnings"}
    assert rep["summary"]["matches_analyzed"] == 10
    assert all(s["data_origin"] == "synthetic" for s in rep["selections"])
    assert "SINTÉTICOS" in rep["disclaimer"]


def test_candidates_respect_request_and_profile(synthetic_world) -> None:
    req = _req()
    rep = _run(synthetic_world, req).to_json_dict()
    prof = risk.get_profile("high")
    sels = {s["selection_id"]: s for s in rep["selections"]}
    assert rep["candidates"], rep["empty_reason"]
    for c in rep["candidates"]:
        legs = [sels[i] for i in c["selection_ids"]]
        assert len(legs) == 2 and len({s["event_id"] for s in legs}) == 2
        assert 1.5 <= c["total_odds"] <= 8.0
        assert c["expected_value"] >= prof.min_combo_ev
        assert c["joint_prob"] >= prof.min_joint_prob
        assert all(s["market"] in req.markets_allowed for s in legs)
    evs = [c["expected_value_low"] for c in rep["candidates"]]
    assert evs == sorted(evs, reverse=True)


def test_selection_probabilities_come_from_the_model(synthetic_world) -> None:
    rep = _run(synthetic_world, _req()).to_json_dict()
    fx = {f.event_id: f for f in read_fixtures(synthetic_world["fixtures"])}
    s = rep["selections"][0]
    m = synthetic_world["model"].predict_matrix(fx[s["event_id"]].home, fx[s["event_id"]].away)
    expected = effective_prob(m, Leg(s["market"], s["pick"], s.get("line")), s["odds"])
    assert s["model_prob"] == pytest.approx(expected, abs=1e-6)
    assert s["model_prob_low"] <= s["model_prob"] <= s["model_prob_high"]


def test_conservative_profile_can_return_empty_with_reason(synthetic_world) -> None:
    rep = _run(synthetic_world, _req(risk_profile="conservative", odds={"min": 6.0, "max": 8.0})).to_json_dict()
    assert rep["candidates"] == []
    assert rep["empty_reason"]
    assert rep["qa"]["status"] != "rejected"


def test_too_many_selections_for_profile(synthetic_world) -> None:
    rep = _run(synthetic_world, _req(risk_profile="conservative", n_selections=5)).to_json_dict()
    assert rep["candidates"] == [] and "máximo 4" in rep["empty_reason"]


def test_date_window_excludes_other_days(synthetic_world) -> None:
    rep = _run(synthetic_world, _req(date_range={"preset": "tomorrow"})).to_json_dict()
    assert rep["summary"]["matches_analyzed"] == 0 and rep["candidates"] == []


def test_stale_odds_are_rejected(synthetic_world) -> None:
    late = synthetic_world["now"] + timedelta(hours=5)  # cuotas de hace > 120 min
    rep = _run(synthetic_world, _req(), now=late).to_json_dict()
    assert rep["candidates"] == []
    assert any("min >" in r for s in rep["selections"] for r in s["risks"])


def test_context_gaps_widen_intervals(synthetic_world) -> None:
    base = _run(synthetic_world, _req()).to_json_dict()
    ev = base["selections"][0]["event_id"]
    ctx = {ev: MatchContext(ev, critical_gaps=["portero titular", "rotaciones"])}
    wide = _run(synthetic_world, _req(), context=ctx).to_json_dict()
    a = next(s for s in base["selections"] if s["event_id"] == ev)
    b = next(s for s in wide["selections"] if s["selection_id"] == a["selection_id"])
    assert b["model_prob_high"] - b["model_prob_low"] > a["model_prob_high"] - a["model_prob_low"] + 0.1
    assert any("crítica" in r for r in b["risks"])


def test_data_origin_mismatch_is_an_error(synthetic_world) -> None:
    with pytest.raises(ValueError, match="data_origin"):
        _run(synthetic_world, _req(data_origin="real"))


def test_bet_builder_uses_score_matrix(synthetic_world, tmp_path) -> None:
    fixtures = read_fixtures(synthetic_world["fixtures"])
    model = synthetic_world["model"]
    best = max(fixtures, key=lambda f: effective_prob(model.predict_matrix(f.home, f.away), Leg("match_result", "home"), 2.0))
    m = model.predict_matrix(best.home, best.away)
    legs = [Leg("match_result", "home"), Leg("total_goals", "over", 2.5)]
    joint = joint_effective_prob(m, legs)
    price = round(1.40 / joint, 2)  # precio generoso para que pase el perfil y poder inspeccionarlo
    rows = list(csv.DictReader(open(synthetic_world["odds"], encoding="utf-8")))
    for r in rows:
        if r["event_id"] == best.event_id and (r["market"], r["pick"]) in {("match_result", "home"), ("total_goals", "over")}:
            r["bet_builder_group"], r["bet_builder_odds"] = "G1", str(price)
    path = tmp_path / "odds_bb.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    req = _req(n_selections=2, n_matches={"min": 1, "max": 1}, allow_same_match=True, odds={"min": 1.5, "max": 50})
    rep = _run(synthetic_world, req, odds_path=path).to_json_dict()
    assert rep["candidates"], rep["empty_reason"]
    c = rep["candidates"][0]
    assert c["joint_prob_method"] == "score_matrix_joint"
    assert c["total_odds_method"] == "bookmaker_same_match_price"
    assert c["total_odds"] == pytest.approx(price)
    assert c["joint_prob"] == pytest.approx(joint, abs=1e-6)
    sels = {s["selection_id"]: s for s in rep["selections"]}
    naive = sels[c["selection_ids"][0]]["model_prob"] * sels[c["selection_ids"][1]]["model_prob"]
    assert abs(c["joint_prob"] - naive) > 0.01  # la correlación importa
    assert rep["qa"]["status"] != "rejected"


def test_qa_rejects_tampered_report(synthetic_world) -> None:
    rep = _run(synthetic_world, _req()).to_json_dict()
    bad = json.loads(json.dumps(rep))
    bad["candidates"][0]["expected_value"] += 0.5
    assert qa.audit(bad, risk.load_config()["profiles"])["status"] == "rejected"
    bad2 = json.loads(json.dumps(rep))
    bad2["candidates"][0]["rationale"] = "Apuesta segura"
    res = qa.audit(bad2, risk.load_config()["profiles"])
    assert any(c["name"] == "no_promises" and not c["passed"] for c in res["checks"])
    bad3 = json.loads(json.dumps(rep))
    s2 = bad3["candidates"][0]["selection_ids"][1]
    for s in bad3["selections"]:
        if s["selection_id"] == s2:
            s["event_id"] = next(x["event_id"] for x in bad3["selections"]
                                 if x["selection_id"] == bad3["candidates"][0]["selection_ids"][0])
    assert qa.audit(bad3, risk.load_config()["profiles"])["status"] == "rejected"


def _as_real(world, tmp_path):
    fx = tmp_path / "fx_real.csv"
    od = tmp_path / "odds_real.csv"
    fx.write_text(open(world["fixtures"], encoding="utf-8").read().replace(",synthetic", ",real"), encoding="utf-8")
    od.write_text(open(world["odds"], encoding="utf-8").read().replace("synthetic-book", "bet365")
                  .replace(",synthetic", ",real"), encoding="utf-8")
    return fx, od


def _run_real(world, fx, od, **over):
    req = _req(data_origin="real", **over)
    return analyze(req, world["model"], read_fixtures(fx), read_odds(od), None, now=world["now"], n_samples=120)


def test_real_analysis_is_gated_when_model_not_validated(synthetic_world, tmp_path, monkeypatch) -> None:
    import betintel.pipeline as pl

    monkeypatch.setattr(pl, "model_validation_status", lambda: {"status": "worse_than_market", "verdict": "x"})
    fx, od = _as_real(synthetic_world, tmp_path)
    rep = _run_real(synthetic_world, fx, od).to_json_dict()
    assert rep["candidates"] == []
    assert "no supera al mercado" in rep["empty_reason"]
    assert rep["validation"]["limitations"][0].startswith("Modelo no validado")
    exp = _run_real(synthetic_world, fx, od, exploratory=True).to_json_dict()
    assert exp["candidates"]
    assert all(c["risk_factors"][0].startswith("EXPLORATORIO") for c in exp["candidates"])
    assert exp["qa"]["status"] != "rejected"


def test_real_analysis_not_gated_when_model_beats_market(synthetic_world, tmp_path, monkeypatch) -> None:
    import betintel.pipeline as pl

    monkeypatch.setattr(pl, "model_validation_status", lambda: {"status": "beats_market", "verdict": "ok",
                                                               "xi": 0.0019, "sources": ["sintético"]})
    fx, od = _as_real(synthetic_world, tmp_path)
    rep = _run_real(synthetic_world, fx, od).to_json_dict()
    assert rep["candidates"]
    assert all("bet365 (introducida manualmente)" == next(s for s in rep["selections"]
               if s["selection_id"] == c["selection_ids"][0])["odds_source"] for c in rep["candidates"])


def test_validation_only_applies_to_the_validated_model() -> None:
    from betintel.pipeline import validation_for_model

    ok = {"status": "beats_market", "verdict": "ok", "xi": 0.0, "sources": ["SP1_2324.csv", "SP1_2425.csv"]}
    assert validation_for_model({"xi": 0.0, "sources": ["SP1_2425.csv"]}, ok)["status"] == "beats_market"
    other_xi = validation_for_model({"xi": 0.0019, "sources": ["SP1_2425.csv"]}, ok)
    assert other_xi["status"] == "not_validated" and "xi" in other_xi["verdict"]
    other_src = validation_for_model({"xi": 0.0, "sources": ["E0_2425.csv"]}, ok)
    assert other_src["status"] == "not_validated"
    assert validation_for_model({"xi": 0.0, "sources": []}, ok)["status"] == "not_validated"
    assert validation_for_model({"xi": 0.0, "l2": 5.0, "sources": ["SP1_2425.csv"]}, ok)["status"] == "not_validated"
    # Un resultado informativo de la mezcla nunca abre la puerta del modelo solo.
    worse = {"status": "worse_than_market", "verdict": "x", "xi": 0.0, "sources": ["SP1_2425.csv"],
             "blend_evaluation": {"result": "beats_market", "used_by_gate": False}}
    assert validation_for_model({"xi": 0.0, "sources": ["SP1_2425.csv"]}, worse)["status"] == "worse_than_market"
    blend = {**ok, "model": "dixon_coles+market_blend"}
    assert validation_for_model({"xi": 0.0, "sources": ["SP1_2425.csv"]}, blend)["status"] == "not_validated"
    bad = {"status": "worse_than_market", "verdict": "x"}
    assert validation_for_model({"xi": 0.0, "sources": ["SP1_2425.csv"]}, bad) is bad
