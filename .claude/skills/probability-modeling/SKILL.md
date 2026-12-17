---
name: probability-modeling
description: Elección, ajuste e interpretación de modelos probabilísticos deportivos (Poisson, Dixon-Coles, Elo, regresión logística, xG) y cálculo de probabilidades de mercados y de probabilidad conjunta con correlación entre selecciones del mismo partido. Úsala al estimar probabilidades, al cambiar un modelo o al combinar selecciones del mismo partido.
---

# Modelización de probabilidades

Las probabilidades las calcula `betintel.models` (`dixon_coles.py`, `markets.py`). Esta Skill define **qué**
modelo usar, **cómo** obtener cada mercado y **cómo** tratar la correlación.

## Qué modelo por mercado (fútbol)

| Mercado | Modelo inicial | Alternativa a comparar (Fase 4) |
|---|---|---|
| 1X2, doble oportunidad, más/menos, ambos marcan, goles de equipo, hándicap asiático | **Dixon-Coles** sobre matriz de marcadores, ponderación temporal exponencial | Poisson independiente; Elo → 1X2 con regresión logística ordinal |
| Córners, tarjetas | **Desactivados** hasta tener modelo validado | Binomial negativa por equipo |

Regla: el modelo más simple que no sea peor que la alternativa en log loss
fuera de muestra. ML solo con ≥ 5 temporadas de datos limpios y si supera a
Dixon-Coles y al mercado de cierre.

Detalles de cada modelo: [references/models.md](references/models.md).

## De la matriz de marcadores a los mercados

Todos los mercados de goles de un partido salen de **una única** matriz
`P[i, j] = P(local marca i, visitante marca j)`, truncada en 10 goles y renormalizada.
Fórmulas: [references/score-matrix-markets.md](references/score-matrix-markets.md).

## Correlación (crítico)

- **Mismo partido:** probabilidad conjunta = suma de `P[i, j]` sobre las celdas donde
  todas las selecciones ganan. Nunca el producto. Ejemplo sintético con λ=1,6 y μ=1,1:
  P(Local) y P(Más 2,5) son ~0,49 y ~0,51, su producto ~0,25, pero la suma de la
  matriz da ~0,30: están correlacionadas positivamente (Poisson independiente; verificado).
- **Selecciones contradictorias** (Más 2,5 y Menos 2,5; Local y Visitante) → conjunta 0
  → descartar.
- **Partidos distintos:** independencia como supuesto declarado. Excepciones a señalar
  en `correlation_notes`: mismo equipo en dos partidos, partidos que deciden la misma
  clasificación a la misma hora.

## Incertidumbre

- Intervalo de cada probabilidad por bootstrap paramétrico (matriz de covarianzas del
  ajuste) con 1 000 réplicas y semilla registrada.
- Si el `sports-data-researcher` reporta `critical_gaps`, el intervalo se ensancha
  (regla inicial: ±3 puntos por hueco crítico, máximo ±10; a calibrar en Fase 4).

## Comprobaciones de calidad

- [ ] Suma de la matriz ≥ 0,999 antes de renormalizar.
- [ ] P(1)+P(X)+P(2) = 1; P(Más L)+P(Menos L) = 1 (líneas no enteras).
- [ ] `p_low ≤ p ≤ p_high`.
- [ ] Modelo, fecha de ajuste y datos de entrenamiento registrados en `provenance`.
- [ ] Ningún modelo nuevo en producción sin informe de `quant-reviewer`.
