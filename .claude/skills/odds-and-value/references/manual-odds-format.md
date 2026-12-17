# Formato de cuotas manuales (bet365)

CSV con cabecera, una fila por selección. Separador coma, decimal con punto.

| Columna | Obligatoria | Ejemplo | Notas |
|---|---|---|---|
| `event_id` | sí | `ESP1-2026-12-18-RMA-ATM` | Igual que en el calendario |
| `market` | sí | `match_result` | Clave de `config/markets.json` |
| `line` | si aplica | `2.5` | Vacía si no hay línea |
| `pick` | sí | `home` | Ver `picks` del mercado |
| `odds` | sí | `2.10` | Decimal europeo |
| `bookmaker` | sí | `bet365` | |
| `retrieved_at` | sí | `2026-12-18T10:05:00+01:00` | Hora en que Pedro la vio |
| `bet_builder_group` | no | `G1` | Mismo valor en varias filas del mismo partido = esas selecciones forman un "Crear apuesta" |
| `bet_builder_odds` | no | `4.75` | Precio conjunto mostrado por bet365 para el grupo |
| `data_origin` | sí | `real` | `synthetic` solo para pruebas |

Para poder des-margenar, introduce **todas** las opciones del mercado (1, X y 2;
Más y Menos de la misma línea).

Convenciones:

- **Hándicap asiático:** `line` es siempre el hándicap del **local** en las dos filas
  (local −0,75 y visitante +0,75 se escriben ambas con `line=-0.75`).
- **"Crear apuesta":** cada fila del grupo lleva su cuota individual en `odds` y el
  precio conjunto que muestra bet365 en `bet_builder_odds` (igual en todas las filas del
  grupo). Solo mercados sin devolución (1X2, doble oportunidad, ambos marcan, líneas
  x,5). El precio conjunto **no** es el producto de cuotas.
- Si hay cuotas de varias casas para la misma selección, el análisis usa bet365 si
  existe y, si no, la más alta, indicando la casa.
