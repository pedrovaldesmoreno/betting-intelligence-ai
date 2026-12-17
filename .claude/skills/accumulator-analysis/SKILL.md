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
2. **Fuente de probabilidad.** Por defecto `probability_source: "market"` con
   `reference_bookmakers: ["pinnacle"]`: el modelo Dixon-Coles NO supera al mercado
   (`config/model_validation.json`), así que el modo `model` devuelve resultado vacío salvo
   `exploratory: true`. Explica a Pedro que en modo mercado el sistema calcula la probabilidad
   real de cada combinada y el margen de bet365, pero no aporta ventaja propia
   (`docs/12-fase-3-pinnacle-vs-bet365.md`).
3. **Partidos y cuotas actuales.** En el momento de la petición:
   `python -m betintel odds-snapshot --league <laliga|premier|…> --out-dir data/live/<fecha-hora>`
   (clave gratuita `THE_ODDS_API_KEY` en `.env`; 2 créditos por liga). Genera
   `fixtures.csv` y `odds.csv` con la hora de cada cuota. Si no hay clave o falla, pide a
   Pedro las cuotas o prepara el CSV con fuentes verificables; nunca las inventes.
   Las cuotas de bet365 se añaden a mano (Skill `odds-and-value`) con los mismos `event_id`
   y su hora; rechaza cuotas sin hora. Avisa si alguna cuota tiene más de 60 minutos.
4. **Contexto.** Delega en `sports-data-researcher` con la lista de partidos: alineaciones
   confirmadas o probables, bajas y sanciones, con fuente y hora. No le pases cuotas. Se
   muestran en el informe (`match_context`) pero **no** modifican probabilidades; los huecos
   críticos amplían la incertidumbre.
5. **Motor.** Modo mercado:
   `python -m betintel analyze --request <req.json> --fixtures data/live/<…>/fixtures.csv --odds data/live/<…>/odds.csv [--context <ctx.json>] --out reports/<id>.json`.
   Modo modelo: añade `--model models/<liga>.json` (ajustado con `betintel fit`, que usa por
   defecto el `xi` y `l2` validados). Genera también `reports/<id>.md`.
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
