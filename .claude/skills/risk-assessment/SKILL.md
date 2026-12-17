---
name: risk-assessment
description: Aplicación de perfiles de riesgo cuantitativos (conservador, moderado, alto, personalizado), análisis de sensibilidad del valor esperado, incertidumbre y correlaciones, stake plano y límites de presupuesto y pérdidas. Úsala al filtrar o explicar combinadas, al configurar un perfil personalizado o cuando se pregunte cuánto apostar.
---

# Evaluación de riesgos

Los umbrales están en `config/risk_profiles.json` y se explican en
`docs/05-perfiles-de-riesgo.md`. El cálculo lo hace `betintel.risk` (Fase 2).

## Métricas por combinada

| Métrica | Definición |
|---|---|
| Probabilidad de acierto | `joint_prob` (y `joint_prob_low`) |
| Probabilidad de fallo | `1 − joint_prob` |
| EV bajo el modelo | `joint_prob · total_odds − 1` |
| EV pesimista | con `p_low` de cada pata |
| Sensibilidad −2 pts | EV con cada `p` rebajada 2 puntos absolutos |
| Margen de error tolerable | reducción relativa uniforme que lleva el EV a 0: `1 − (1/(O·p))^(1/n)` |
| Riesgo de correlación | nº de patas por partido y método de conjunta |
| Incertidumbre | `low/medium/high` según anchura media de intervalos: < 0,08 / < 0,15 / resto |

## Perfil personalizado

Mismas claves que los perfiles predefinidos, cada una dentro de `custom_bounds`.
Rechaza valores fuera de rango y, siempre, `min_combo_ev ≤ 0`.

## Stake y presupuesto

- Stake sugerido = `stake_pct_bankroll × bankroll actual`, acotado por
  `max_stake_per_bet`. Es una referencia; el sistema no apuesta.
- Si se alcanzó `max_loss_per_day` o `max_loss_per_month`, stake sugerido = 0 y se dice.
- Prohibido: martingala, "recuperar pérdidas", subir stake tras una racha, Kelly completo.

Ejemplos de lectura de sensibilidad: [references/sensitivity-examples.md](references/sensitivity-examples.md).

## Comprobaciones de calidad

- [ ] Toda candidata presentada cumple todos los umbrales del perfil o se marca
      `passes_profile=false` con `rejection_reasons`.
- [ ] Stake sugerido ≤ límites del usuario.
- [ ] Ningún texto presenta el EV como ganancia esperada segura.
