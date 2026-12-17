# Cierre de la Fase 4 — Backtesting y validación

Fecha: 2026-12-17.

## Resultado

El modelo Dixon-Coles **no supera al mercado**. Estado registrado en
`config/model_validation.json`: `worse_than_market`.

| Comparación (test 2023/24–2025/26) | n | Log loss modelo | Log loss referencia | Diferencia (IC 95 %) |
|---|---|---|---|---|
| 1X2 vs cierre bet365 | 1.140 | 0,9834 | 0,9544 | +0,0290 [+0,0098, +0,0585] |
| 1X2 vs cierre Pinnacle | 948 | — | — | +0,0323 [+0,0095, +0,0681] |
| Over/Under 2,5 vs cierre bet365 | 1.140 | — | — | IC [+0,0028, +0,0248] |

Por temporada (modelo / cierre bet365): 2023/24 0,9674 / 0,9513 · 2024/25 0,9732 / 0,9470 ·
2025/26 1,0095 / 0,9647.

- `xi` elegido en validación (2022/23) sin tocar el periodo de test: 0,0.
- Simulación de apuestas: ninguna de las 24 variantes tiene IC 95 % del ROI por encima de 0.
  CLV medio entre −4,3 % y −5,1 %.
- Revisión `quant-reviewer` (2 rondas): resultado aceptado con reservas.

## Consecuencia

La puerta de validación bloquea los análisis con datos reales: devuelve lista vacía con el
motivo. Con `exploratory=true` se muestran marcadas como EXPLORATORIO. Desde este cierre la
puerta solo acepta `beats_market` si el modelo cargado tiene el mismo `xi` y sus fuentes están
entre las validadas; si no, el estado es `not_validated`. `betintel fit` usa ahora `xi` 0,0
por defecto, coherente con el valor validado.

## Acciones pendientes de la revisión

1. Cobertura de Pinnacle por temporada, comparación en las mismas filas y Shin también para Pinnacle.
2. Validación de `xi` con origen móvil y rejilla 0,001–0,008.
3. Prior o regularización para equipos que vuelven tras descender; contar su uso.
4. Bootstrap por bloques semanales.
5. Estado por mercado (O/U 2,5 incluido en el veredicto).

## Tests

149 tests pasan; `tools/check_project.py`: 252 comprobaciones, 0 errores.
