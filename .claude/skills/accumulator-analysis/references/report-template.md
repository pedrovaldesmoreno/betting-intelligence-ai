# Plantilla del informe

```markdown
## Resumen
Fecha: {summary.date} · Deporte: {summary.sport} · Competiciones: {summary.competitions}
Partidos analizados: {summary.matches_analyzed} · Selecciones evaluadas: {summary.selections_evaluated}
Cuota objetivo: {summary.target_odds} · Riesgo: {summary.risk_profile}
Origen de datos: {data_origin}   ← si es "synthetic", poner "DATOS SINTÉTICOS – DEMOSTRACIÓN" en negrita

## Combinada {n}: {combination_id}

| Partido | Mercado | Selección | Cuota (fuente, hora) | Prob. estimada [intervalo] |
|---|---|---|---|---|
| {home} – {away} | {label_es} | {pick} {line} | {odds} ({odds_source}, {odds_retrieved_at}) | {model_prob:.1%} [{model_prob_low:.1%}–{model_prob_high:.1%}] |

- Cuota total: {total_odds:.2f} ({total_odds_method})
- Probabilidad conjunta estimada: {joint_prob:.1%} (cota inferior {joint_prob_low:.1%}; método {joint_prob_method})
- Probabilidad de fallo: {fail_prob:.1%}
- Valor esperado bajo el modelo: {expected_value:+.1%} por unidad (con cota inferior: {expected_value_low:+.1%})
- Sensibilidad: EV con −2 pts por selección {sensitivity.ev_if_probs_minus_2pts:+.1%}; el EV llega a 0 si las probabilidades bajan un {sensitivity.breakeven_prob_shrink:.1%}
- Incertidumbre: {uncertainty_level}
- Correlaciones: {correlation_notes}
- Riesgos principales: {risk_factors}
- Motivos: {rationale}
- Stake sugerido: {suggested_stake} (fracción fija del bankroll según perfil)

## Comparativa
{comparison}

## Validación
- Fuentes: {validation.sources[*].name} ({retrieved_at})
- Datos incompletos: {validation.data_gaps}
- Supuestos: {validation.assumptions}
- Limitaciones: {validation.limitations}
- Auditoría QA: {qa.status}

> Estimaciones de un modelo estadístico, no predicciones seguras. El valor esperado
> positivo bajo el modelo no implica beneficio: el modelo puede estar equivocado.
```
