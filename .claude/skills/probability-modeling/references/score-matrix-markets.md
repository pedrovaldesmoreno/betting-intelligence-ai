# Mercados desde la matriz de marcadores P[i, j]

i = goles local, j = goles visitante.

| Mercado | Probabilidad |
|---|---|
| Local (1) | Σ P[i,j], i > j |
| Empate (X) | Σ P[i,i] |
| Visitante (2) | Σ P[i,j], i < j |
| 1X / 12 / X2 | sumas de las anteriores |
| Más de L goles | Σ P[i,j], i + j > L |
| Ambos marcan (sí) | Σ P[i,j], i ≥ 1 y j ≥ 1 |
| Local más de L | Σ P[i,j], i > L |
| Hándicap asiático local h (línea entera o media) | gana: i − j + h > 0; devuelve: i − j + h = 0 |
| Hándicap de cuarto (p. ej. −0,75) | mitad del stake a −0,5 y mitad a −1,0 |

**Pago esperado del hándicap asiático** (por unidad, cuota o):
`E = P(gana)·(o − 1) + P(medio gana)·(o − 1)/2 − P(medio pierde)/2 − P(pierde)`.
El EV del hándicap se calcula así, no con una probabilidad binaria.

**Conjunta del mismo partido:** `Σ P[i,j]` sobre celdas que satisfacen todas las
condiciones. Para hándicaps con devolución dentro de una combinada, la casa recalcula la
cuota de la pata como 1: se modela como pago esperado de la combinada (Fase 2).
