"""Tests del verificador de coherencia: el proyecto pasa y los errores se detectan."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import check_project as cp

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str) -> dict:
    return json.loads((ROOT / "examples" / "synthetic" / name).read_text(encoding="utf-8"))


def test_project_is_coherent() -> None:
    rep = cp.run()
    assert rep.errors == []
    assert rep.warnings == []
    assert rep.checks > 100


def test_frontmatter_parser_reads_scalars_and_lists() -> None:
    fm, body = cp.parse_frontmatter("---\nname: x\nflag: true\nn: 3\nskills:\n  - a\n  - b\n---\nbody")
    assert fm == {"name": "x", "flag": True, "n": 3, "skills": ["a", "b"]}
    assert body == "body"


def test_frontmatter_must_start_on_first_line() -> None:
    with pytest.raises(ValueError):
        cp.parse_frontmatter("\n---\nname: x\n---\n")


def test_synthetic_examples_validate_against_schemas() -> None:
    assert cp.validate(_load("request.json"), cp.load_schema("analysis_request")) == []
    assert cp.validate(_load("report.json"), cp.load_schema("analysis_report")) == []


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda r: r["request"].update(n_selections=11), "n_selections"),
        (lambda r: r["request"].update(risk_profile="yolo"), "risk_profile"),
        (lambda r: r["selections"][0].update(odds=1.0), "odds"),
        (lambda r: r["selections"][0].update(model_prob=1.5), "model_prob"),
        (lambda r: r["selections"][0].pop("odds_retrieved_at"), "odds_retrieved_at"),
        (lambda r: r["selections"][0].update(data_origin="inventado"), "data_origin"),
        (lambda r: r["candidates"][0].update(selection_ids=["S1"]), "selection_ids"),
        (lambda r: r.update(extra_field=1), "extra_field"),
    ],
)
def test_schema_rejects_invalid_reports(mutate, fragment: str) -> None:
    report = copy.deepcopy(_load("report.json"))
    mutate(report)
    errors = cp.validate(report, cp.load_schema("analysis_report"))
    assert any(fragment in e for e in errors), errors


def _example_errors(report: dict, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    (tmp_path / "request.json").write_text(json.dumps(report["request"]), encoding="utf-8")
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(cp, "EXAMPLES_DIR", tmp_path)
    rep = cp.Report()
    risk, markets = cp.check_config(rep)
    cp.check_examples(rep, risk, markets)
    return rep.errors


def test_same_match_treated_as_independent_is_detected(monkeypatch, tmp_path) -> None:
    report = copy.deepcopy(_load("report.json"))
    report["selections"][0]["event_id"] = "SYN-002"  # S1 y S2 pasan a ser del mismo partido
    errors = _example_errors(report, monkeypatch, tmp_path)
    assert any("mismo partido" in e for e in errors), errors


def test_math_inconsistency_is_detected(monkeypatch, tmp_path) -> None:
    report = copy.deepcopy(_load("report.json"))
    report["candidates"][0]["expected_value"] = 0.5
    errors = _example_errors(report, monkeypatch, tmp_path)
    assert any("EV incoherente" in e for e in errors), errors


def test_approved_candidate_with_negative_ev_is_detected(monkeypatch, tmp_path) -> None:
    report = copy.deepcopy(_load("report.json"))
    report["candidates"][1]["passes_profile"] = True
    report["candidates"][1]["rejection_reasons"] = []
    errors = _example_errors(report, monkeypatch, tmp_path)
    assert any("EV bajo el mínimo" in e for e in errors), errors


def test_real_report_with_synthetic_selection_is_detected(monkeypatch, tmp_path) -> None:
    report = copy.deepcopy(_load("report.json"))
    report["data_origin"] = "real"
    errors = _example_errors(report, monkeypatch, tmp_path)
    assert errors


def test_risk_profiles_are_monotonic() -> None:
    rep = cp.Report()
    cp.check_config(rep)
    assert rep.errors == []


def test_optional_crosscheck_with_jsonschema() -> None:
    """Si jsonschema está instalado, confirma que el validador propio coincide."""
    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource

    schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "schemas").glob("*.json")}
    registry = Registry().with_resources(
        (name, Resource.from_contents(s)) for name, s in schemas.items()
    )
    validator = jsonschema.Draft202012Validator(schemas["analysis_report.schema.json"], registry=registry)
    assert list(validator.iter_errors(_load("report.json"))) == []
