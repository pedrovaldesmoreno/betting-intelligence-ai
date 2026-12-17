---
name: odds-and-value
description: Registro y análisis de cuotas (bet365 manual, Pinnacle y otras fuentes identificadas), probabilidad implícita, margen del operador, des-margenado, valor esperado y detección de posibles diferencias entre probabilidad estimada e implícita. Úsala al introducir o revisar cuotas, al calcular valor o cuando se pregunte si una cuota "tiene valor".
---

# Cuotas y valor

## Reglas de origen de cuotas (innegociables)

1. **bet365:** solo cuotas que Pedro introduce a mano con hora de consulta, con el
   formato de [references/manual-odds-format.md](references/manual-odds-format.md).
   Nunca inventes, estimes ni "recuerdes" una cuota de bet365. Nunca hagas scraping.
2. **Otras casas:** solo vía API autorizada (Pinnacle por The Odds API en Fase 3),
   etiquetadas con su nombre real.
3. Toda cuota lleva `odds_source` y `odds_retrieved_at` con zona horaria. Sin hora → se
   rechaza.
4. Cuota más antigua que `max_odds_age_minutes` del perfil → advertencia; el motor la
   excluye salvo que Pedro la confirme.

## Cálculos (siempre con código)

Script sin dependencias: `${CLAUDE_SKILL_DIR}/scripts/odds_math.py`

```bash
python "${CLAUDE_SKILL_DIR}/scripts/odds_math.py" devig --odds 2.10 3.40 3.60 --method shin
python "${CLAUDE_SKILL_DIR}/scripts/odds_math.py" ev --prob 0.52 --odds 2.05
```

| Concepto | Fórmula | Función |
|---|---|---|
| Implícita | `1/cuota` | `implied_prob` |
| Margen | `Σ 1/cuota − 1` | `overround` |
| Sin margen | proporcional / potencia / Shin | `devig_*` |
| EV por unidad | `p·cuota − 1` | `expected_value` |
| Antigüedad | `ahora − retrieved_at` | `odds_age_minutes` |

Cuándo usar cada des-margenado: [references/devig-methods.md](references/devig-methods.md).

## Cómo interpretar el "valor"

- **Valor = EV > 0 con la probabilidad del modelo**, y se exige además `edge_low`
  según el perfil. Una cuota alta no es valor.
- Si la probabilidad del modelo difiere mucho de la implícita sin margen de Pinnacle
  (> 8 puntos), **sospecha primero del modelo o de los datos** (lesión no recogida,
  alineación, error de cuota) y márcalo en `risks`.
- El margen de bet365 hace que la implícita con margen sobrestime la probabilidad real;
  compara siempre contra la implícita sin margen cuando haya mercado completo.

## Ejemplo

[examples/manual-odds.csv](examples/manual-odds.csv) (sintético).

## Comprobaciones de calidad

- [ ] Ninguna cuota sin fuente u hora.
- [ ] `implied_prob = 1/odds` (tolerancia 1e-9).
- [ ] Des-margenado solo sobre mercados completos (1X2 con 3 cuotas, O/U con 2).
- [ ] Margen típico: 1X2 entre 2 % y 12 %; fuera de rango → revisar errores de copia.
