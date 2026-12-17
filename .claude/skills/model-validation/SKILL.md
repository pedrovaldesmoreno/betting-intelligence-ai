---
name: model-validation
description: Protocolo de backtesting y validación de modelos y estrategias de apuestas - validación temporal walk-forward sin fugas de información, calibración, Brier score, log loss, RPS, ROI histórico con intervalos, comparación con referencias de mercado y detección de sobreajuste. Úsala al ejecutar o interpretar un backtest, al comparar modelos o antes de afirmar que un modelo o estrategia funciona.
---

# Validación de modelos y backtesting

El backtest lo ejecuta `betintel.backtest`. Esta Skill fija el protocolo y cómo leer
los resultados.

```bash
python -m betintel backtest --csv data/raw/SP1_2122.csv … data/raw/SP1_2526.csv \
       --min-train 380 --xi-grid 0 0.0019 0.004 --validation-until 2023-07-01 \
       --out reports/backtest_SP1.json --save-status config/model_validation.json
```

- xi se elige en el periodo de validación (antes de `--validation-until`); el test empieza
  después y no interviene en la elección.
- Cada referencia se compara con el modelo en SUS partidos (con su `n`) y con IC 95 % de la
  diferencia de log loss por bootstrap de partidos. Desglose por temporada.
- CLV = probabilidad de cierre sin margen × cuota tomada − 1. Incluye "apostar a todo"
  como referencia de las simulaciones.
- `--save-status` guarda el veredicto (`beats_market`, `inconclusive`, `worse_than_market`).
  Mientras no sea `beats_market`, los análisis reales no muestran candidatas salvo con
  `"exploratory": true` (marcadas EXPLORATORIO).

## Protocolo obligatorio

1. **Datos:** CSV de football-data.co.uk (resultados + cuotas bet365 y Pinnacle de
   apertura y cierre). Registrar temporadas, ligas y número de partidos.
2. **Walk-forward:** para cada jornada *t*, ajustar solo con partidos de fecha < *t*;
   predecir *t*; avanzar. Los hiperparámetros (ξ de Dixon-Coles, K de Elo) se eligen en
   un periodo de validación anterior al de prueba, nunca en el de prueba.
3. **Cuotas para el ROI:** las de **apertura** (o las disponibles a la hora simulada de
   decisión). Las de cierre solo como referencia de calidad (CLV), no para simular
   apuestas.
4. **Referencias** (el modelo debe compararse con todas):
   - Implícita sin margen de Pinnacle al cierre (la más exigente).
   - Implícita sin margen de bet365.
   - Frecuencias base (p. ej. % histórico de victorias locales).
5. **Métricas:** ver [references/metrics.md](references/metrics.md).
6. **Etiquetado de resultados:** `simulated` (backtest), `historical_reference`
   (referencias de mercado) y `recorded_real` (apuestas reales que Pedro registre).
   No se mezclan en tablas ni gráficos sin etiqueta.

## Lectura honesta

- Peor log loss que el mercado de cierre ⇒ el "valor" detectado es probablemente
  error del modelo. Decirlo explícitamente.
- ROI con < 1 000 apuestas simuladas: dar siempre el intervalo bootstrap; si incluye
  0, "no hay evidencia de rentabilidad".
- Cada variante probada (umbrales, perfiles, ligas) es una prueba múltiple: informar
  cuántas se probaron.
- Rendimiento histórico ≠ rentabilidad futura.

Checklist de fugas y sobreajuste: [references/leakage-checklist.md](references/leakage-checklist.md).

## Comprobaciones de calidad

- [ ] Test automático de fuga temporal en verde.
- [ ] Tabla modelo vs. referencias con las mismas filas (mismos partidos).
- [ ] Intervalos en ROI y métricas.
- [ ] Revisión del subagente `quant-reviewer` adjunta.
