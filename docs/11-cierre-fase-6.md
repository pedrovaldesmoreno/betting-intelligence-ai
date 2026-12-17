# Cierre de la Fase 6 (mejora del modelo de goles)

Fecha: 2026-12-17.

## Qué se añadió

- Regularización L2 de ataques y defensas (`fit_dixon_coles(l2=...)`).
- Elección conjunta de `xi` y `l2` con validación de origen móvil en cinco temporadas
  (2018/19–2022/23, 1.900 partidos). El test (2023/24–2025/26) no se usa para elegir.
- Equipos con menos de 3 partidos efectivos usan el prior de ascendido; se cuentan las
  predicciones con goles esperados fuera de [0,05, 6].
- Mezcla logarítmica del modelo con la cuota de apertura de bet365 (`models/blend.py`), con
  pesos elegidos en validación. Solo informativa: la puerta no la usa.
- Revisión de la Fase 4: bootstrap por semanas, Pinnacle con Shin y en las mismas filas,
  cobertura de Pinnacle por temporada, estado por mercado, variantes informadas por separado.
- `score_matrix` amplía la matriz ante goles esperados extremos en vez de detener el backtest.

## Resultado (LaLiga, 9 temporadas 2017/18–2025/26)

Elegidos en validación: `xi` = 0,001, `l2` = 10 (óptimo interior de la rejilla 3/10/20/50).
0 predicciones extremas.

| Test 2023/24–2025/26 | Fase 4 | Fase 6 |
|---|---|---|
| 1X2: modelo − cierre bet365 (n = 1.140) | +0,0290 [+0,0098, +0,0585] | +0,0187 [+0,0094, +0,0280] |
| 1X2: modelo − cierre Pinnacle (n = 948) | +0,0323 | +0,0210 [+0,0107, +0,0320] |
| O/U 2,5: modelo − cierre bet365 | peor | +0,0088 [+0,0007, +0,0171] |

- Estado: `worse_than_market` en 1X2 y en O/U 2,5. Peor en las tres temporadas.
- Apuestas simuladas: ninguna de las 8 variantes con IC del ROI por encima de 0. CLV ≈ −4,6 %.
- Mezcla: el peso del modelo elegido en validación es 0,002 (1X2) y 0 (O/U). Es decir, la
  validación dice que el modelo no aporta información a la cuota de apertura.
- Revisión `quant-reviewer`: sin fugas; veredicto aceptado con reservas.

## Conclusión

La mejora es real (un tercio menos de distancia al mercado) pero insuficiente. Un modelo de
goles basado solo en resultados no contiene información que el mercado no tenga ya. Para
avanzar haría falta información distinta (p. ej. xG, alineaciones confirmadas), no más ajuste
del mismo modelo. La puerta de validación sigue cerrada para análisis reales.

## Tests

162 tests pasan; `tools/check_project.py`: 0 errores.
