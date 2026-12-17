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
| `bet_builder_group` | no | `G1` | Mismo valor en varias filas = precio "Crear apuesta" conjunto |
| `bet_builder_odds` | no | `4.75` | Precio conjunto mostrado por bet365 para el grupo |
| `data_origin` | sí | `real` | `synthetic` solo para pruebas |

Para poder des-margenar, introduce **todas** las opciones del mercado (1, X y 2;
Más y Menos de la misma línea).
