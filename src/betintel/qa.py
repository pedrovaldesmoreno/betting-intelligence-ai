"""Comprobaciones automáticas de un informe (solo biblioteca estándar, trabaja con dicts).

Las usa el pipeline antes de devolver un informe, el comando ``betintel validate`` y
el subagente ``qa-auditor`` como primer paso. No sustituyen la auditoría manual.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime
from typing import Any

from betintel.schema import load_schema, validate

TOL = 1e-6
FORBIDDEN = re.compile(r"apuesta segura|garantizad|ganancia segura|sin riesgo|\bfija\b", re.IGNORECASE)


def _check(checks: list[dict[str, Any]], name: str, ok: bool, detail: str = "") -> None:
    item: dict[str, Any] = {"name": name, "passed": bool(ok)}
    if detail:
        item["detail"] = detail
    checks.append(item)


def _profile_limits(report: dict[str, Any], profiles: dict[str, Any] | None) -> dict[str, Any] | None:
    req = report["request"]
    if req["risk_profile"] == "custom":
        return req.get("custom_risk")
    return None if profiles is None else profiles.get(req["risk_profile"])


def audit(report: dict[str, Any], profiles: dict[str, Any] | None = None,
          now: datetime | None = None) -> dict[str, Any]:
    """Devuelve ``{"status": ..., "checks": [...]}`` con el formato del esquema."""
    checks: list[dict[str, Any]] = []
    schema_errors = validate(report, load_schema("analysis_report"))
    _check(checks, "schema", not schema_errors, "; ".join(schema_errors[:5]))
    if schema_errors:
        return {"status": "rejected", "checks": checks}

    req = report["request"]
    sels = {s["selection_id"]: s for s in report["selections"]}
    origin = report["data_origin"]

    bad_origin = [s["selection_id"] for s in sels.values() if s["data_origin"] != origin]
    _check(checks, "data_origin_consistent", not bad_origin, ", ".join(bad_origin))
    _check(checks, "synthetic_labelled", origin == "real" or "SINTÉTIC" in (report.get("disclaimer") or "").upper(),
           "un informe sintético debe decirlo en el aviso")

    math_err = []
    for s in sels.values():
        sid = s["selection_id"]
        if abs(s["implied_prob"] - 1 / s["odds"]) > TOL:
            math_err.append(f"{sid}: implied_prob")
        if abs(s["edge"] - (s["model_prob"] * s["odds"] - 1)) > TOL:
            math_err.append(f"{sid}: edge")
        if abs(s["edge_low"] - (s["model_prob_low"] * s["odds"] - 1)) > TOL:
            math_err.append(f"{sid}: edge_low")
        if not s["model_prob_low"] - TOL <= s["model_prob"] <= s["model_prob_high"] + TOL:
            math_err.append(f"{sid}: intervalo")
    _check(checks, "selection_math", not math_err, ", ".join(math_err))

    allowed = set(req["markets_allowed"]) - set(req.get("markets_excluded", []))
    used = {sels[i]["market"] for c in report["candidates"] for i in c["selection_ids"] if i in sels}
    _check(checks, "markets_allowed", used <= allowed, ", ".join(sorted(used - allowed)))

    limits = _profile_limits(report, profiles)
    combo_err, corr_err, constraint_err, dup_err = [], [], [], []
    for c in report["candidates"]:
        cid = c["combination_id"]
        missing = [i for i in c["selection_ids"] if i not in sels]
        if missing:
            combo_err.append(f"{cid}: selecciones inexistentes {missing}")
            continue
        legs = [sels[i] for i in c["selection_ids"]]
        events = Counter(s["event_id"] for s in legs)
        if abs(c["fail_prob"] - (1 - c["joint_prob"])) > TOL:
            combo_err.append(f"{cid}: fail_prob")
        if abs(c["expected_value"] - (c["joint_prob"] * c["total_odds"] - 1)) > TOL:
            combo_err.append(f"{cid}: expected_value")
        if abs(c["expected_value_low"] - (c["joint_prob_low"] * c["total_odds"] - 1)) > TOL:
            combo_err.append(f"{cid}: expected_value_low")
        if c["joint_prob_low"] > c["joint_prob"] + TOL:
            combo_err.append(f"{cid}: joint_prob_low > joint_prob")
        if c["n_matches"] != len(events):
            combo_err.append(f"{cid}: n_matches")
        if max(events.values()) > 1:
            if c["joint_prob_method"] == "product_independent":
                corr_err.append(f"{cid}: mismo partido tratado como independiente")
            if c["total_odds_method"] == "product_independent_matches":
                corr_err.append(f"{cid}: cuota del mismo partido multiplicada")
        else:
            if abs(c["total_odds"] - math.prod(s["odds"] for s in legs)) > 1e-4:
                combo_err.append(f"{cid}: total_odds")
        if len(legs) != req["n_selections"]:
            constraint_err.append(f"{cid}: {len(legs)} selecciones ≠ {req['n_selections']}")
        if not req["odds"]["min"] - TOL <= c["total_odds"] <= req["odds"]["max"] + TOL:
            constraint_err.append(f"{cid}: cuota total fuera de rango")
        nm = req.get("n_matches") or {}
        if nm.get("min") and len(events) < nm["min"] or nm.get("max") and len(events) > nm["max"]:
            constraint_err.append(f"{cid}: nº de partidos fuera de rango")
        if not req.get("allow_same_match", False) and max(events.values()) > 1:
            constraint_err.append(f"{cid}: mismo partido no permitido")
        if c["passes_profile"]:
            if c.get("rejection_reasons"):
                constraint_err.append(f"{cid}: aprobada con motivos de rechazo")
            if limits and (c["expected_value"] < limits["min_combo_ev"] - TOL
                           or c["joint_prob"] < limits["min_joint_prob"] - TOL):
                constraint_err.append(f"{cid}: no cumple el perfil")
        elif not c.get("rejection_reasons"):
            constraint_err.append(f"{cid}: rechazada sin motivo")
        keys = [(s["event_id"], s["market"], s.get("line"), s["pick"]) for s in legs]
        if len(set(keys)) != len(keys):
            dup_err.append(f"{cid}: selección repetida")
        by_market = Counter((s["event_id"], s["market"], s.get("line")) for s in legs)
        if any(v > 1 for v in by_market.values()):
            dup_err.append(f"{cid}: dos opciones del mismo mercado y partido")
    _check(checks, "combination_math", not combo_err, ", ".join(combo_err))
    _check(checks, "correlation_handling", not corr_err, ", ".join(corr_err))
    _check(checks, "user_constraints", not constraint_err, ", ".join(constraint_err))
    _check(checks, "no_duplicates_or_contradictions", not dup_err, ", ".join(dup_err))

    _check(checks, "empty_result_explained", bool(report["candidates"]) or bool(report.get("empty_reason")))

    stale = []
    if now is not None and limits:
        for s in sels.values():
            if s["selection_id"] in {i for c in report["candidates"] for i in c["selection_ids"]}:
                age = (now - datetime.fromisoformat(s["odds_retrieved_at"])).total_seconds() / 60
                if age > limits["max_odds_age_minutes"] + TOL:
                    stale.append(f"{s['selection_id']}: {age:.0f} min")
    _check(checks, "odds_freshness", not stale, ", ".join(stale))

    no_source = [s["selection_id"] for s in sels.values() if not s["odds_source"].strip()]
    _check(checks, "odds_have_source", not no_source, ", ".join(no_source))

    texts = [report.get("comparison") or "", report.get("empty_reason") or ""]
    texts += [c["rationale"] for c in report["candidates"]] + [s["justification"] for s in sels.values()]
    bad_words = sorted({m.group(0) for t in texts for m in FORBIDDEN.finditer(t)})
    _check(checks, "no_promises", not bad_words, ", ".join(bad_words))

    critical = {"schema", "data_origin_consistent", "selection_math", "combination_math",
                "correlation_handling", "user_constraints", "no_duplicates_or_contradictions",
                "empty_result_explained", "odds_have_source", "markets_allowed"}
    failed = {c["name"] for c in checks if not c["passed"]}
    status = "rejected" if failed & critical else "approved_with_warnings" if failed or origin == "synthetic" else "approved"
    return {"status": status, "checks": checks}
