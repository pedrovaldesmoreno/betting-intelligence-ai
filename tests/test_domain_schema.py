"""Los tipos pydantic y los JSON Schema deben describir el mismo contrato."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from betintel import domain
from betintel.schema import load_schema

PAIRS = [
    (domain.AnalysisRequest, "analysis_request"),
    (domain.Selection, "selection"),
    (domain.Combination, "combination"),
    (domain.AnalysisReport, "analysis_report"),
]


@pytest.mark.parametrize(("model", "schema"), PAIRS)
def test_fields_and_required_match(model: type[BaseModel], schema: str) -> None:
    s = load_schema(schema)
    assert set(model.model_fields) == set(s["properties"])
    required_py = {n for n, f in model.model_fields.items() if f.is_required()}
    assert required_py <= set(s["required"])
    # Lo obligatorio en el esquema debe ser obligatorio u opcional con valor por defecto en pydantic.
    assert set(s["required"]) <= set(model.model_fields)


def _req(**over):
    base = {"sport": "football", "date_range": {"preset": "today"}, "n_selections": 3,
            "odds": {"min": 2, "max": 10}, "risk_profile": "moderate", "markets_allowed": ["btts"],
            "data_origin": "real"}
    base.update(over)
    return domain.AnalysisRequest.model_validate(base)


@pytest.mark.parametrize(
    "over",
    [
        {"n_selections": 1}, {"n_selections": 11}, {"odds": {"min": 5, "max": 2}},
        {"odds": {"min": 2, "max": 5, "target": 6}}, {"risk_profile": "custom"},
        {"n_matches": {"max": 2}}, {"date_range": {"preset": "custom"}}, {"sport": "tennis"},
        {"markets_allowed": []}, {"extra": 1},
    ],
)
def test_request_validation(over) -> None:
    with pytest.raises(ValidationError):
        _req(**over)


def test_request_same_match_allows_fewer_matches() -> None:
    r = _req(n_matches={"max": 2}, allow_same_match=True)
    assert r.allowed_markets() == {"btts"}
