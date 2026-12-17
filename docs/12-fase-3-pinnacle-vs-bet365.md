# Fase 3 (parte 1) — ¿Aporta Pinnacle, disponible al decidir, frente a bet365?

Fecha: 2026-12-17. Comando: `betintel backtest-sharp`. Validación 2017/18–2022/23 (elige umbral
y des-margenado, 16 variantes), test 2023/24–2025/26 evaluado una vez. Sin columnas de cierre
en la decisión.

## Calidad 1X2 en test (log loss)

| Datos | n | Pinnacle previo | bet365 previo | bet365 cierre | Pinnacle previo − bet365 cierre |
|---|---|---|---|---|---|
| LaLiga | 949 | 0,9498 | 0,9493 | 0,9492 | +0,0006 [−0,0037, +0,0048] |
| 5 grandes ligas | 4.406 | 0,9601 | 0,9606 | 0,9591 | +0,0010 [−0,0009, +0,0029] |

Las tres cuotas son prácticamente igual de informativas.

## Estrategia en test (variante elegida en validación)

| Datos | Mercado | Variante | Apuestas | ROI [IC 95 %] | Estado |
|---|---|---|---|---|---|
| LaLiga | 1X2 | 2 %, multiplicativo | 51 | −42,7 % [−82,8 %, +4,4 %] | inconclusive |
| LaLiga | O/U 2,5 | — | — | (< 100 apuestas en validación) | not_validated |
| 5 ligas | 1X2 | 4 %, Shin | 25 | −17,8 % [−80,2 %, +56,9 %] | inconclusive |
| 5 ligas | O/U 2,5 | 0 %, Shin | 31 | −14,7 % [−64,0 %, +42,6 %] | inconclusive |

- Las variantes con mejor ROI en validación pierden en test; ninguna variante de test tiene un
  IC del ROI por encima de 0, y dos son significativamente negativas.
- Las temporadas 2017/18 y 2018/19 no tienen `P>2.5` en ninguna liga.

## Conclusión

No hay evidencia de que comparar Pinnacle previo con bet365 previo dé ventaja. La cuota de
Pinnacle sí sirve como **probabilidad de referencia bien calibrada** (tan buena como el cierre),
pero no como fuente de valor frente a bet365.
