---
name: accumulator-analysis
description: Flujo completo del Orchestrator para analizar partidos y construir combinadas candidatas con los parámetros del usuario (deporte, fecha, nº de selecciones y partidos, cuota mín/máx/objetivo, perfil de riesgo, mercados). Úsala cuando Pedro pida un análisis de combinadas o apuestas.
when_to_use: "analiza combinadas para mañana", "búscame una combinada de 4 selecciones a cuota 6", "/accumulator-analysis hoy conservador 3 selecciones"
argument-hint: "[fecha] [nº selecciones] [cuota objetivo] [perfil de riesgo] [mercados]"
disable-model-invocation: true
---

# Análisis de combinadas (Orchestrator)

Petición del usuario: $ARGUMENTS

Eres el Orchestrator. Coordinas; **no calculas a mano** ningún número. Lee antes
`CLAUDE.md` si no está en contexto.

## Pasos

1. **Construir la petición.** Convierte lo pedido en un `AnalysisRequest`
   (`schemas/analysis_request.schema.json`). Si falta un parámetro obligatorio, usa el
   valor por defecto documentado abajo y dilo; si es ambiguo y cambia el resultado
   (p. ej. perfil de riesgo), pregunta una vez.
   - Por defecto: fútbol, `today`, perfil `moderate`, mercados con `mvp_status=enabled`
     en `config/markets.json`, `allow_same_match=false`, 5 candidatas.
   - Comprueba: `2 ≤ n_selections ≤ 10`; `min ≤ target ≤ max`; si
     `n_matches.max < n_selections` exige `allow_same_match=true`.
   - Avisa si la cuota objetivo es incompatible con el perfil: p. ej. con
     `min_joint_prob=0.20`, una cuota justa superior a 5 es inalcanzable incluso con
     EV 0 (cuota·p ≥ 1 ⇒ p ≥ 1/cuota).
2. **Partidos.** Hasta la Fase 3 (APIs), el calendario es un CSV `fixtures.csv`
   (`event_id,competition,home,away,kickoff,data_origin`) que prepara Pedro o tú con
   fuentes verificables. Los nombres de equipo deben coincidir con los del modelo
   (los de football-data.co.uk).
3. **Contexto.** Delega en el subagente `sports-data-researcher` con la lista de
   partidos. No le pases cuotas.
4. **Cuotas.** Sigue la Skill `odds-and-value`: cuotas de bet365 solo manuales;
   referencia de Pinnacle si está configurada. Rechaza cuotas sin hora.
5. **Modelo y motor.** Si no hay modelo reciente: `python -m betintel fit --csv data/raw/<liga>_<temporada>.csv … --out models/<liga>.json`.
   Después: `python -m betintel analyze --request <req.json> --model models/<liga>.json --fixtures <fixtures.csv> --odds <odds.csv> [--context <ctx.json>] --out reports/<id>.json`
   (genera también `reports/<id>.md`).
   Usa las Skills `probability-modeling` y `risk-assessment` solo para interpretar.
6. **Auditoría.** Delega en `qa-auditor` con la ruta del informe. Si rechaza, corrige la
   causa (datos, parámetros) y repite una vez; si vuelve a rechazar, presenta resultado
   vacío con los motivos.
7. **Presentación.** Usa [references/report-template.md](references/report-template.md).
   Todos los números se copian del JSON, nunca se reescriben ni redondean de forma
   distinta a la plantilla.

## Reglas de presentación

- Si `candidates` está vacío: dilo en la primera línea y explica `empty_reason` y qué
  parámetro habría que relajar (sin animar a hacerlo).
- Señala siempre: antigüedad de cuotas, supuestos de independencia, huecos de datos.
- Nunca: "segura", "fija", "garantizada", proyecciones de ganancias, ni sugerir subir
  stake.

## Comprobaciones de calidad antes de responder

- [ ] Cada número del texto aparece en el JSON del informe.
- [ ] `qa.status` ≠ `rejected`.
- [ ] Ninguna selección `synthetic` en un informe `real`.
- [ ] Combinadas del mismo partido con precio "Crear apuesta" introducido por Pedro.

Ejemplo de petición y salida esperada (sintético): [examples/ejemplo-sintetico.md](examples/ejemplo-sintetico.md).
