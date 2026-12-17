"""Genera examples/synthetic/{request,report}.json con números coherentes.

Todos los datos son SINTÉTICOS. Las probabilidades del "modelo" son valores fijados a
mano para la demostración; las cuotas, EV, probabilidades conjuntas y sensibilidades se
calculan con odds_math.py para que el ejemplo sea matemáticamente coherente.

Uso: python tools/build_synthetic_example.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "odds-and-value" / "scripts"))

import odds_math as om  # noqa: E402

OUT = ROOT / "examples" / "synthetic"
RETRIEVED = {"SYN-001": "2026-12-18T10:05:00+01:00", "SYN-002": "2026-12-18T10:07:00+01:00"}
MATCHES = {
    "SYN-001": ("Equipo Sintético A", "Equipo Sintético B", "2026-12-18T21:00:00+01:00"),
    "SYN-002": ("Equipo Sintético C", "Equipo Sintético D", "2026-12-18T18:30:00+01:00"),
}
MARKET_ODDS = {
    ("SYN-001", "match_result", None): {"home": 2.10, "draw": 3.40, "away": 3.60},
    ("SYN-002", "total_goals", 2.5): {"over": 1.95, "under": 1.85},
}
# (id, evento, mercado, línea, pick, p_modelo, p_low, p_high)
LEGS = [
    ("S1", "SYN-001", "match_result", None, "home", 0.50, 0.47, 0.53),
    ("S2", "SYN-002", "total_goals", 2.5, "over", 0.55, 0.51, 0.59),
    ("S3", "SYN-002", "total_goals", 2.5, "under", 0.45, 0.41, 0.49),
]


def r(x: float) -> float:
    return round(x, 6)


def selection(leg: tuple) -> dict:
    sid, ev, market, line, pick, p, lo, hi = leg
    book = MARKET_ODDS[(ev, market, line)]
    odds = book[pick]
    fair = om.devig_multiplicative(list(book.values()))[list(book).index(pick)]
    home, away, ko = MATCHES[ev]
    return {
        "selection_id": sid, "event_id": ev, "sport": "football",
        "competition": "Liga Sintética", "match": {"home": home, "away": away},
        "kickoff": ko, "market": market, "line": line, "pick": pick, "odds": odds,
        "odds_source": "synthetic-book (DATO SINTÉTICO)", "odds_retrieved_at": RETRIEVED[ev],
        "implied_prob": r(om.implied_prob(odds)), "fair_implied_prob": r(fair),
        "devig_method": "multiplicative", "model_prob": p, "model_prob_low": lo,
        "model_prob_high": hi, "model_name": "synthetic-fixed-probabilities",
        "edge": r(om.expected_value(p, odds)), "edge_low": r(om.expected_value(lo, odds)),
        "justification": "Probabilidad fijada a mano para la demostración (sintético).",
        "risks": ["Dato sintético: no representa ningún partido real"],
        "data_origin": "synthetic",
    }


def combination(cid: str, sels: list[dict], profile: dict) -> dict:
    total = math.prod(s["odds"] for s in sels)
    p = math.prod(s["model_prob"] for s in sels)
    p_low = math.prod(s["model_prob_low"] for s in sels)
    p_m2 = math.prod(s["model_prob"] - 0.02 for s in sels)
    n = len(sels)
    ev, ev_low, ev_m2 = p * total - 1, p_low * total - 1, p_m2 * total - 1
    shrink = 1 - (1 / (total * p)) ** (1 / n) if ev > 0 else 0.0
    reasons = []
    if ev < profile["min_combo_ev"]:
        reasons.append(f"EV {ev:+.1%} < mínimo del perfil {profile['min_combo_ev']:+.1%}")
    if ev_low < profile["min_combo_ev_low"]:
        reasons.append(f"EV pesimista {ev_low:+.1%} < {profile['min_combo_ev_low']:+.1%}")
    if ev_m2 < profile["min_ev_if_probs_minus_2pts"]:
        reasons.append(f"EV con -2 pts {ev_m2:+.1%} < {profile['min_ev_if_probs_minus_2pts']:+.1%}")
    if p < profile["min_joint_prob"]:
        reasons.append(f"Probabilidad conjunta {p:.1%} < {profile['min_joint_prob']:.1%}")
    for s in sels:
        if s["model_prob"] < profile["min_leg_model_prob"]:
            reasons.append(f"{s['selection_id']}: probabilidad {s['model_prob']:.0%} < {profile['min_leg_model_prob']:.0%}")
        if s["edge_low"] < profile["min_leg_edge_low"]:
            reasons.append(f"{s['selection_id']}: edge pesimista {s['edge_low']:+.1%} < {profile['min_leg_edge_low']:+.1%}")
    passes = not reasons
    return {
        "combination_id": cid, "selection_ids": [s["selection_id"] for s in sels],
        "n_matches": len({s["event_id"] for s in sels}), "total_odds": r(total),
        "total_odds_method": "product_independent_matches", "joint_prob": r(p),
        "joint_prob_low": r(p_low), "joint_prob_method": "product_independent",
        "fail_prob": r(1 - p), "expected_value": r(ev), "expected_value_low": r(ev_low),
        "sensitivity": {"ev_if_probs_minus_2pts": r(ev_m2), "breakeven_prob_shrink": r(shrink)},
        "uncertainty_level": "low",
        "correlation_notes": ["Partidos distintos: independencia asumida"],
        "risk_factors": ["Datos sintéticos de demostración"],
        "rationale": "Ejemplo sintético para ilustrar el formato y los filtros del perfil.",
        "suggested_stake": r(profile["stake_pct_bankroll"] * 500) if passes else None,
        "passes_profile": passes, "rejection_reasons": reasons,
    }


def main() -> None:
    profile = json.loads((ROOT / "config" / "risk_profiles.json").read_text(encoding="utf-8"))["profiles"]["moderate"]
    request = {
        "sport": "football", "competitions": ["Liga Sintética"],
        "date_range": {"preset": "tomorrow", "timezone": "Europe/Madrid"},
        "n_selections": 2, "n_matches": {"min": 2, "max": 2},
        "odds": {"min": 2.5, "max": 4.5, "target": 3.5}, "risk_profile": "moderate",
        "markets_allowed": ["match_result", "total_goals"], "allow_same_match": False,
        "max_candidates": 5, "budget": {"bankroll": 500, "max_stake_per_bet": 10, "currency": "EUR"},
        "data_origin": "synthetic",
    }
    sels = [selection(leg) for leg in LEGS]
    by_id = {s["selection_id"]: s for s in sels}
    cands = [
        combination("C1", [by_id["S1"], by_id["S2"]], profile),
        combination("C2", [by_id["S1"], by_id["S3"]], profile),
    ]
    report = {
        "report_id": "synthetic-demo-001", "created_at": "2026-12-18T10:10:00+01:00",
        "data_origin": "synthetic", "request": request,
        "summary": {"date": "2026-12-18", "sport": "football", "competitions": ["Liga Sintética"],
                    "matches_analyzed": 2, "selections_evaluated": len(sels),
                    "target_odds": 3.5, "risk_profile": "moderate"},
        "selections": sels, "candidates": cands,
        "comparison": "C1 cumple el perfil moderado; C2 tiene cuota parecida pero EV negativo y se descarta.",
        "empty_reason": None,
        "validation": {
            "sources": [{"name": "Datos sintéticos generados por tools/build_synthetic_example.py",
                         "retrieved_at": "2026-12-18T10:10:00+01:00"}],
            "data_gaps": ["Todo el contenido es sintético"],
            "assumptions": ["Independencia entre partidos distintos"],
            "limitations": ["Probabilidades fijadas a mano; no proceden de un modelo ajustado"],
        },
        "qa": {"status": "approved_with_warnings",
               "checks": [{"name": "synthetic_labelled", "passed": True, "detail": "Informe y selecciones marcados synthetic"}]},
        "provenance": {"code_version": "fase-1", "model_versions": {"synthetic": "0"}, "random_seed": None},
        "disclaimer": "DATOS SINTÉTICOS – DEMOSTRACIÓN. No es un análisis real ni una recomendación.",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, obj in (("request.json", request), ("report.json", report)):
        (OUT / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Escrito en {OUT}")


if __name__ == "__main__":
    main()
