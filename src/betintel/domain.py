"""Tipos de dominio (pydantic). Espejo de ``schemas/*.schema.json``.

Un test comprueba que los campos coinciden con los esquemas, para que el contrato no
se desincronice.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DataOrigin = Literal["real", "synthetic"]
RiskProfileName = Literal["conservative", "moderate", "high", "custom"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def to_json_dict(self) -> dict[str, Any]:
        """Serializa para JSON: omite los None de campos opcionales y conserva los de
        campos obligatorios (p. ej. ``empty_reason: null``), como exigen los esquemas."""
        return _dump(self)


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        out: dict[str, Any] = {}
        for name, info in type(value).model_fields.items():
            v = getattr(value, name)
            if v is None and not info.is_required():
                continue
            out[name] = _dump(v)
        return out
    if isinstance(value, list):
        return [_dump(v) for v in value]
    if isinstance(value, dict):
        return {k: _dump(v) for k, v in value.items()}
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


# ---------------------------------------------------------------------- petición

class DateRange(_Strict):
    preset: Literal["today", "tomorrow", "next_days", "custom"]
    days: int | None = Field(default=None, ge=1, le=7)
    start: date | None = None
    end: date | None = None
    timezone: str = "Europe/Madrid"

    @model_validator(mode="after")
    def _check(self) -> DateRange:
        if self.preset == "custom" and (self.start is None or self.end is None):
            raise ValueError("custom exige start y end")
        if self.start and self.end and self.start > self.end:
            raise ValueError("start posterior a end")
        if self.preset == "next_days" and self.days is None:
            raise ValueError("next_days exige days")
        return self


class MatchCount(_Strict):
    min: int | None = Field(default=None, ge=1, le=10)
    max: int | None = Field(default=None, ge=1, le=10)


class OddsRange(_Strict):
    min: float = Field(gt=1)
    max: float = Field(gt=1)
    target: float | None = Field(default=None, gt=1)

    @model_validator(mode="after")
    def _check(self) -> OddsRange:
        if self.min > self.max:
            raise ValueError("cuota mínima mayor que la máxima")
        if self.target is not None and not self.min <= self.target <= self.max:
            raise ValueError("la cuota objetivo debe estar entre la mínima y la máxima")
        return self


class Budget(_Strict):
    bankroll: float | None = Field(default=None, ge=0)
    max_stake_per_bet: float | None = Field(default=None, ge=0)
    max_loss_per_day: float | None = Field(default=None, ge=0)
    max_loss_per_month: float | None = Field(default=None, ge=0)
    currency: str = "EUR"


class AnalysisRequest(_Strict):
    sport: Literal["football"]
    competitions: list[str] = Field(default_factory=list)
    date_range: DateRange
    n_selections: int = Field(ge=2, le=10)
    n_matches: MatchCount | None = None
    odds: OddsRange
    risk_profile: RiskProfileName
    custom_risk: dict[str, float] | None = None
    markets_allowed: list[str] = Field(min_length=1)
    markets_excluded: list[str] = Field(default_factory=list)
    allow_same_match: bool = False
    max_candidates: int = Field(default=5, ge=1, le=20)
    exploratory: bool = False
    probability_source: Literal["model", "market"] = "model"
    reference_bookmakers: list[str] = Field(default_factory=lambda: ["pinnacle"], min_length=1)
    budget: Budget | None = None
    data_origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> AnalysisRequest:
        if self.risk_profile == "custom" and not self.custom_risk:
            raise ValueError("risk_profile=custom exige custom_risk")
        nm = self.n_matches
        if nm and nm.min and nm.max and nm.min > nm.max:
            raise ValueError("n_matches.min mayor que n_matches.max")
        if nm and nm.min and nm.min > self.n_selections:
            raise ValueError("no puede haber más partidos que selecciones")
        max_matches = nm.max if nm and nm.max else self.n_selections
        if max_matches < self.n_selections and not self.allow_same_match:
            raise ValueError("menos partidos que selecciones exige allow_same_match=true")
        return self

    def allowed_markets(self) -> set[str]:
        return set(self.markets_allowed) - set(self.markets_excluded)


# ---------------------------------------------------------------------- selección y combinada

class MatchTeams(_Strict):
    home: str
    away: str


class Selection(_Strict):
    selection_id: str
    event_id: str
    sport: str
    competition: str
    match: MatchTeams
    kickoff: datetime
    market: str
    line: float | None = None
    pick: str
    odds: float = Field(gt=1)
    odds_source: str
    odds_retrieved_at: datetime
    odds_age_minutes: float | None = Field(default=None, ge=0)
    implied_prob: float = Field(ge=0, le=1)
    fair_implied_prob: float | None = Field(ge=0, le=1)
    devig_method: Literal["multiplicative", "power", "shin"] | None = None
    model_prob: float = Field(ge=0, le=1)
    model_prob_low: float = Field(ge=0, le=1)
    model_prob_high: float = Field(ge=0, le=1)
    model_name: str | None = None
    edge: float
    edge_low: float
    justification: str
    risks: list[str] = Field(default_factory=list)
    context_refs: list[str] = Field(default_factory=list)
    data_origin: DataOrigin


class Sensitivity(_Strict):
    ev_if_probs_minus_2pts: float
    breakeven_prob_shrink: float


class Combination(_Strict):
    combination_id: str
    selection_ids: list[str] = Field(min_length=2, max_length=10)
    n_matches: int = Field(ge=1)
    total_odds: float = Field(gt=1)
    total_odds_method: Literal["product_independent_matches", "bookmaker_same_match_price", "mixed"]
    joint_prob: float = Field(ge=0, le=1)
    joint_prob_low: float = Field(ge=0, le=1)
    joint_prob_method: Literal["product_independent", "score_matrix_joint", "mixed"]
    fail_prob: float = Field(ge=0, le=1)
    expected_value: float
    expected_value_low: float
    sensitivity: Sensitivity
    uncertainty_level: Literal["low", "medium", "high"] | None = None
    correlation_notes: list[str]
    risk_factors: list[str]
    rationale: str
    suggested_stake: float | None = Field(default=None, ge=0)
    passes_profile: bool
    rejection_reasons: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------- informe

class Summary(_Strict):
    date: str
    sport: str
    competitions: list[str]
    matches_analyzed: int = Field(ge=0)
    selections_evaluated: int = Field(ge=0)
    target_odds: float | None
    risk_profile: str


class Source(_Strict):
    name: str
    url: str | None = None
    retrieved_at: datetime


class Validation(_Strict):
    sources: list[Source]
    data_gaps: list[str]
    assumptions: list[str]
    limitations: list[str]


class QACheck(_Strict):
    name: str
    passed: bool
    detail: str | None = None


class QAResult(_Strict):
    status: Literal["approved", "approved_with_warnings", "rejected"]
    checks: list[QACheck]


class Provenance(_Strict):
    code_version: str
    model_versions: dict[str, str]
    random_seed: int | None = None


class ContextFact(_Strict):
    fact_id: str
    category: Literal["injury", "suspension", "lineup", "rest", "competition_context", "weather", "other"]
    team: Literal["home", "away", "both"] | None = None
    statement: str = Field(min_length=1)
    status: Literal["confirmed", "probable", "not_available"]
    source_name: str
    source_url: str = Field(min_length=1)
    retrieved_at: datetime


class MatchContextReport(_Strict):
    event_id: str
    facts: list[ContextFact]
    critical_gaps: list[str]


class AnalysisReport(_Strict):
    report_id: str
    created_at: datetime
    data_origin: DataOrigin
    request: AnalysisRequest
    summary: Summary
    selections: list[Selection]
    candidates: list[Combination]
    comparison: str | None = None
    empty_reason: str | None
    validation: Validation
    qa: QAResult
    provenance: Provenance
    disclaimer: str | None = None
    match_context: list[MatchContextReport] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> AnalysisReport:
        if not self.candidates and not self.empty_reason:
            raise ValueError("un informe sin candidatas debe explicar empty_reason")
        return self
