"""Modo «probabilidad de mercado» con DATOS SINTÉTICOS (casa de referencia sintética)."""

from __future__ import annotations

import csv

import numpy as np
import pytest

from betintel.data.inputs import read_fixtures, read_odds
from betintel.domain import AnalysisRequest
from betintel.models.dixon_coles import score_matrix
from betintel.models.markets import Leg, effective_prob
from betintel.pipeline import analyze, market_matrices
from betintel.schema import load_schema, validate


def _with_reference(world, tmp_path, margin: float = 0.025):
    """Copia odds.csv y añade una casa 'sharp-ref' con la probabilidad REAL + margen pequeño."""
    params = world["params"]
    teams = params["teams"]
    pos = {t: k for k, t in enumerate(teams)}
    rows = list(csv.DictReader(open(world["odds"], encoding="utf-8")))
    truth = {}
    for f in read_fixtures(world["fixtures"]):
        h, a = pos[f.home], pos[f.away]
        lam = float(np.exp(params["home"] + params["attack"][h] + params["defence"][a]))
        mu = float(np.exp(params["attack"][a] + params["defence"][h]))
        m = score_matrix(lam, mu, params["rho"])
        truth[f.event_id] = m
        for market, line, picks in (("match_result", None, ("home", "draw", "away")), ("total_goals", 2.5, ("over", "under"))):
            for p in picks:
                prob = effective_prob(m, Leg(market, p, line), 2.0)
                rows.append(rows[0] | {"event_id": f.event_id, "market": market, "line": "" if line is None else line,
                                       "pick": p, "odds": round(1 / (prob * (1 + margin)), 3), "bookmaker": "sharp-ref"})
    out = tmp_path / "odds_ref.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return out, truth


def _req(**over) -> AnalysisRequest:
    base = {"sport": "football", "date_range": {"preset": "today", "timezone": "Europe/Madrid"},
            "n_selections": 2, "odds": {"min": 1.5, "max": 8.0, "target": 3.0}, "risk_profile": "high",
            "markets_allowed": ["match_result", "double_chance", "total_goals", "btts"],
            "data_origin": "synthetic", "probability_source": "market", "reference_bookmakers": ["sharp-ref"]}
    return AnalysisRequest.model_validate(base | over)


def test_market_matrix_reproduces_reference(synthetic_world, tmp_path) -> None:
    od, truth = _with_reference(synthetic_world, tmp_path)
    quotes = read_odds(od)
    ev = next(iter(truth))
    central, variants, info = market_matrices(ev, quotes, ["sharp-ref"])
    assert info["books"] == ["sharp-ref"] and info["with_over_under"] and info["fit_error"] < 0.005
    assert len(variants) == 3
    for leg in (Leg("match_result", "home"), Leg("btts", "yes"), Leg("total_goals", "over", 3.5)):
        assert effective_prob(central, leg, 2.0) == pytest.approx(effective_prob(truth[ev], leg, 2.0), abs=0.02)
    assert market_matrices(ev, quotes, ["nobody"]) is None


def test_analysis_in_market_mode(synthetic_world, tmp_path) -> None:
    od, _ = _with_reference(synthetic_world, tmp_path)
    w = synthetic_world
    rep = analyze(_req(), None, read_fixtures(w["fixtures"]), read_odds(od), None, now=w["now"]).to_json_dict()
    assert validate(rep, load_schema("analysis_report")) == []
    assert rep["qa"]["status"] != "rejected"
    sels = rep["selections"]
    assert sels and all(s["model_name"] == "mercado(sharp-ref)" for s in sels)
    assert not any("sharp-ref" in s["odds_source"] for s in sels)        # la referencia no es cuota de apuesta
    assert rep["validation"]["limitations"][0].startswith("Probabilidades implícitas")
    assert rep["provenance"]["model_versions"] == {"market_implied": "sharp-ref"}
    # El margen del 5 % de la casa sintética frente a la referencia deja casi todas las selecciones con EV < 0.
    assert np.mean([s["edge"] < 0 for s in sels]) > 0.6


def test_market_mode_is_not_blocked_by_model_gate(synthetic_world, tmp_path, monkeypatch) -> None:
    import betintel.pipeline as pl

    monkeypatch.setattr(pl, "model_validation_status", lambda: {"status": "worse_than_market", "verdict": "x"})
    od, _ = _with_reference(synthetic_world, tmp_path)
    w = synthetic_world
    rep = analyze(_req(), None, read_fixtures(w["fixtures"]), read_odds(od), None, now=w["now"]).to_json_dict()
    assert not any("Modelo no validado" in x for x in rep["validation"]["limitations"])


def test_model_mode_still_requires_model(synthetic_world) -> None:
    w = synthetic_world
    with pytest.raises(ValueError):
        analyze(_req(probability_source="model"), None, read_fixtures(w["fixtures"]), read_odds(w["odds"]), None,
                now=w["now"])


def test_lineups_appear_as_context_without_changing_probabilities(synthetic_world, tmp_path) -> None:
    import json

    from betintel import report
    from betintel.data.inputs import read_context

    od, truth = _with_reference(synthetic_world, tmp_path)
    w = synthetic_world
    ev = next(iter(truth))
    ctx_path = tmp_path / "ctx.json"
    ctx_path.write_text(json.dumps([{"event_id": ev, "critical_gaps": [], "facts": [
        {"fact_id": f"{ev}-f1", "category": "lineup", "team": "home", "statement": "Once titular confirmado (DATO SINTÉTICO)",
         "status": "confirmed", "source": {"name": "Fuente sintética", "url": "https://example.org/lineup"},
         "retrieved_at": "2026-12-18T09:00:00+01:00"}]}]), encoding="utf-8")
    fx, q = read_fixtures(w["fixtures"]), read_odds(od)
    with_ctx = analyze(_req(), None, fx, q, read_context(ctx_path), now=w["now"]).to_json_dict()
    without = analyze(_req(), None, fx, q, None, now=w["now"]).to_json_dict()
    assert validate(with_ctx, load_schema("analysis_report")) == []
    assert with_ctx["match_context"][0]["facts"][0]["category"] == "lineup"
    assert [s["model_prob"] for s in with_ctx["selections"]] == [s["model_prob"] for s in without["selections"]]
    md = report.to_markdown(with_ctx)
    assert "Contexto de los partidos" in md and "Once titular confirmado" in md
