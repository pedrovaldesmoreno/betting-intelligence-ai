"""Informe en Markdown a partir del JSON (plantilla de la Skill accumulator-analysis)."""

from __future__ import annotations

from typing import Any

MARKET_LABELS = {
    "match_result": "1X2", "double_chance": "Doble oportunidad", "total_goals": "Más/menos goles",
    "btts": "Ambos marcan", "asian_handicap": "Hándicap asiático", "team_total_goals": "Goles de equipo",
}
PICK_LABELS = {
    "home": "Local", "draw": "Empate", "away": "Visitante", "over": "Más de", "under": "Menos de",
    "yes": "Sí", "no": "No", "home_over": "Local más de", "home_under": "Local menos de",
    "away_over": "Visitante más de", "away_under": "Visitante menos de",
}


def _pick(s: dict[str, Any]) -> str:
    label = PICK_LABELS.get(s["pick"], s["pick"])
    if s.get("line") is None:
        return label
    if s["market"] == "asian_handicap":
        line = s["line"] if s["pick"] == "home" else -s["line"]
        return f"{label} {line:+g}"
    return f"{label} {s['line']:g}"


def _pct(x: float) -> str:
    return f"{x:.1%}"


def to_markdown(r: dict[str, Any]) -> str:
    sm = r["summary"]
    out = []
    if r["data_origin"] == "synthetic":
        out.append("**DATOS SINTÉTICOS – DEMOSTRACIÓN**\n")
    out += [
        "## Resumen",
        f"- Fecha: {sm['date']} · Deporte: {sm['sport']} · Competiciones: {', '.join(sm['competitions']) or '—'}",
        f"- Partidos analizados: {sm['matches_analyzed']} · Selecciones evaluadas: {sm['selections_evaluated']}",
        f"- Cuota objetivo: {sm['target_odds'] if sm['target_odds'] is not None else '—'} · Riesgo: {sm['risk_profile']}",
        "",
    ]
    sels = {s["selection_id"]: s for s in r["selections"]}
    if not r["candidates"]:
        out += ["## Combinadas candidatas", "", f"**Ninguna combinada supera los criterios.** {r['empty_reason']}", ""]
    for c in r["candidates"]:
        out += [f"## Combinada {c['combination_id']}", "",
                "| Partido | Mercado | Selección | Cuota (fuente, hora) | Prob. estimada [intervalo] |",
                "|---|---|---|---|---|"]
        for sid in c["selection_ids"]:
            s = sels[sid]
            out.append(
                f"| {s['match']['home']} – {s['match']['away']} | {MARKET_LABELS.get(s['market'], s['market'])} "
                f"| {_pick(s)} | {s['odds']:.2f} ({s['odds_source']}, {s['odds_retrieved_at']}) "
                f"| {_pct(s['model_prob'])} [{_pct(s['model_prob_low'])}–{_pct(s['model_prob_high'])}] |")
        sens = c["sensitivity"]
        out += [
            "",
            f"- Cuota total: {c['total_odds']:.2f} ({c['total_odds_method']})",
            f"- Probabilidad conjunta estimada: {_pct(c['joint_prob'])} (cota inferior {_pct(c['joint_prob_low'])}; {c['joint_prob_method']})",
            f"- Probabilidad de fallo: {_pct(c['fail_prob'])}",
            f"- Valor esperado bajo el modelo: {c['expected_value']:+.1%} por unidad (pesimista {c['expected_value_low']:+.1%})",
            f"- Sensibilidad: con −2 pts por selección {sens['ev_if_probs_minus_2pts']:+.1%}; "
            f"el EV llega a 0 si las probabilidades bajan un {_pct(sens['breakeven_prob_shrink'])}",
            f"- Incertidumbre: {c.get('uncertainty_level', '—')}",
            f"- Correlaciones: {' '.join(c['correlation_notes'])}",
            f"- Riesgos: {' '.join(c['risk_factors'])}",
            f"- Motivos: {c['rationale']}",
            f"- Stake sugerido: {c['suggested_stake'] if c.get('suggested_stake') is not None else '— (sin bankroll)'}",
            "",
        ]
    if r.get("match_context"):
        names = {s["event_id"]: f"{s['match']['home']} – {s['match']['away']}" for s in r["selections"]}
        out += ["## Contexto de los partidos (informativo: no cambia las probabilidades)", ""]
        for mc in r["match_context"]:
            out.append(f"**{names.get(mc['event_id'], mc['event_id'])}**")
            for f in mc["facts"]:
                out.append(f"- [{f['category']}, {f['status']}] {f['statement']} — {f['source_name']} "
                           f"({f['source_url']}, {f['retrieved_at']})")
            out += [f"- Sin verificar: {g}" for g in mc["critical_gaps"]]
            out.append("")
    if r.get("comparison"):
        out += ["## Comparativa", r["comparison"], ""]
    v = r["validation"]
    out += ["## Validación", "- Fuentes:"]
    out += [f"  - {s['name']} ({s['retrieved_at']})" for s in v["sources"]]
    out += ["- Datos incompletos:"] + [f"  - {g}" for g in v["data_gaps"] or ["—"]]
    out += ["- Supuestos:"] + [f"  - {a}" for a in v["assumptions"]]
    out += ["- Limitaciones:"] + [f"  - {x}" for x in v["limitations"]]
    failed = [c["name"] for c in r["qa"]["checks"] if not c["passed"]]
    out += [f"- Auditoría automática: {r['qa']['status']}" + (f" (fallan: {', '.join(failed)})" if failed else ""), ""]
    if r.get("disclaimer"):
        out += [f"> {r['disclaimer']}", ""]
    return "\n".join(out)
