# 05 · Perfiles de riesgo

Los perfiles son **umbrales numéricos** (`config/risk_profiles.json`), no etiquetas.
Valores iniciales razonados y **no calibrados**: la Fase 4 los revisará con backtesting.

| Métrica | Conservador | Moderado | Alto | Qué controla |
|---|---|---|---|---|
| `min_leg_model_prob` | 0,55 | 0,40 | 0,25 | Probabilidad mínima de cada selección |
| `min_leg_edge_low` | 0,00 | −0,02 | −0,05 | EV de cada pata usando la cota inferior de probabilidad |
| `max_leg_prob_width` | 0,12 | 0,18 | 0,25 | Incertidumbre máxima (`p_high − p_low`) |
| `max_legs` | 4 | 6 | 10 | Selecciones máximas |
| `max_legs_per_match` | 1 | 2 | 3 | Exposición a un mismo partido |
| `min_joint_prob` | 0,20 | 0,08 | 0,01 | Probabilidad conjunta mínima |
| `min_combo_ev` | +3 % | +3 % | +2 % | EV central mínimo (siempre > 0) |
| `min_combo_ev_low` | 0 % | −5 % | −15 % | EV con probabilidades en cota inferior |
| `min_ev_if_probs_minus_2pts` | 0 % | −5 % | −15 % | Robustez ante error de 2 puntos por pata |
| `max_odds_age_minutes` | 30 | 60 | 120 | Cuotas obsoletas |
| `stake_pct_bankroll` | 1 % | 0,5 % | 0,25 % | Stake plano sugerido |

Notas de diseño:

- **Más riesgo ≠ más stake.** Un perfil "alto" admite combinadas de menor probabilidad,
  cuya varianza es mayor; por eso su stake sugerido es *menor*.
- **Todos** los perfiles exigen EV central positivo: una cuota alta no es valor.
- El stake es una fracción fija del bankroll actual: baja automáticamente tras
  pérdidas y nunca sube para "recuperar". No se usa Kelly completo; si se muestra
  Kelly fraccional será solo como referencia informativa y acotada por el perfil.
- Límites de pérdida diaria/mensual (`budget` en la petición) bloquean nuevas
  sugerencias de stake cuando se alcanzan.
- Perfil **personalizado**: mismas claves, dentro de `custom_bounds`.
