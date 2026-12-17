# 08 · Uso (Fase 2)

Todos los comandos desde la carpeta del proyecto con el entorno activado
(`source .venv/bin/activate` en Mac; `.\.venv\Scripts\Activate.ps1` en Windows).

## 1. Demostración con datos sintéticos

```bash
python -m betintel demo --risk high          # o conservative / moderate
```

Genera `reports/demo/report.json` y `report.md`. Todo está marcado como sintético.

## 2. Datos históricos reales (football-data.co.uk)

```bash
python -m betintel download --division SP1 --seasons 2324 2425 2526
python -m betintel fit --csv data/raw/SP1_2324.csv data/raw/SP1_2425.csv data/raw/SP1_2526.csv \
                       --out models/SP1.json
```

Códigos de liga habituales: `SP1` LaLiga, `SP2` Segunda, `E0` Premier League, `I1`
Serie A, `D1` Bundesliga, `F1` Ligue 1. `--as-of AAAA-MM-DD` fija la fecha de corte
(solo se usan partidos anteriores).

## 3. Preparar un análisis real

1. **Petición** (`req.json`), según `schemas/analysis_request.schema.json`:

```json
{
  "sport": "football",
  "competitions": ["LaLiga"],
  "date_range": {"preset": "tomorrow", "timezone": "Europe/Madrid"},
  "n_selections": 3,
  "odds": {"min": 3.0, "max": 6.0, "target": 4.5},
  "risk_profile": "moderate",
  "markets_allowed": ["match_result", "double_chance", "total_goals", "btts"],
  "budget": {"bankroll": 500, "max_stake_per_bet": 10, "max_loss_per_day": 20},
  "data_origin": "real"
}
```

2. **Calendario** (`fixtures.csv`). Los nombres de los equipos deben ser los de
   football-data.co.uk (los que aparecen en el modelo):

```csv
event_id,competition,home,away,kickoff,data_origin
SP1-20261219-BET-GIR,LaLiga,Betis,Girona,2026-12-19T21:00:00+01:00,real
```

3. **Cuotas de bet365** (`odds.csv`), copiadas por ti con la hora a la que las ves.
   Formato completo en `.claude/skills/odds-and-value/references/manual-odds-format.md`.

4. **Contexto** opcional (`ctx.json`): la salida del subagente `sports-data-researcher`.
   Cada hueco crítico amplía 3 puntos el intervalo de probabilidad (máximo 10).

## 4. Ejecutar y auditar

```bash
python -m betintel analyze --request req.json --model models/SP1.json \
       --fixtures fixtures.csv --odds odds.csv --context ctx.json --out reports/2026-12-19.json
python -m betintel validate reports/2026-12-19.json --now 2026-12-19T12:00:00+01:00
```

O, desde Claude Code: `/accumulator-analysis mañana 3 selecciones cuota 4.5 moderado`.

## 5. Backtesting y estado del modelo

```bash
python -m betintel download --division SP1 --seasons 2122 2223
python -m betintel backtest --csv data/raw/SP1_2122.csv data/raw/SP1_2223.csv data/raw/SP1_2324.csv \
       data/raw/SP1_2425.csv data/raw/SP1_2526.csv --min-train 380 --xi-grid 0 0.0019 0.004 \
       --validation-until 2023-07-01 --out reports/backtest_SP1.json --save-status config/model_validation.json
```

Fase 6: con más temporadas de validación (origen móvil), regularización `l2` y la mezcla con
la cuota de apertura:

```bash
python -m betintel download --division SP1 --seasons 1718 1819 1920 2021
python -m betintel backtest --csv data/raw/SP1_1718.csv ... data/raw/SP1_2526.csv --min-train 380 \
       --xi-grid 0.001 0.002 --l2-grid 3 10 20 50 --blend \
       --validation-until 2023-07-01 --out reports/backtest_SP1_f6.json --save-status config/model_validation.json
```

Mientras `config/model_validation.json` no diga `beats_market` (en 1X2 **y** en Over/Under 2,5),
un análisis real devuelve resultado vacío salvo que la petición incluya `"exploratory": true`.
La puerta solo acepta el veredicto si el modelo cargado tiene el mismo `xi`, el mismo `l2` y
fuentes incluidas en las validadas. La mezcla se guarda en `blend_evaluation` solo como información (`used_by_gate: false`); además debe mejorar su propia entrada (la cuota de apertura). Equipos con menos de 3 partidos efectivos usan el prior de ascendido.

## 6. Cómo leer el resultado

- **Resultado vacío** es frecuente y correcto: con la incertidumbre real del modelo, pocas
  selecciones superan los umbrales. El informe explica por qué.
- `model_prob_low/high`: intervalo del 90 % por incertidumbre de parámetros (más
  huecos de contexto). Los perfiles usan la cota inferior.
- `expected_value` es bajo los supuestos del modelo; `expected_value_low` con cotas
  inferiores. Ninguno es una ganancia esperada real.

## 7. Modo mercado (Fase 3): cuotas y alineaciones del momento

1. Clave gratuita de The Odds API en `.env`: `THE_ODDS_API_KEY=...` (no se sube a git).
2. Cuotas actuales de las casas europeas (incluye Pinnacle):

   ```bash
   python -m betintel odds-snapshot --league laliga --out-dir data/live/2026-12-19T1000
   ```

3. Añade a `data/live/…/odds.csv` las cuotas de bet365 a mano (`bookmaker=bet365`, hora con zona).
4. Contexto (alineaciones, bajas) del researcher en `ctx.json`, con fuente y hora.
5. Petición con `"probability_source": "market"` y `"reference_bookmakers": ["pinnacle"]`:

   ```bash
   python -m betintel analyze --request req.json --fixtures data/live/…/fixtures.csv \
          --odds data/live/…/odds.csv --context ctx.json --out reports/2026-12-19.json
   ```

La probabilidad sale de la matriz de marcadores ajustada a las cuotas sin margen de Pinnacle
(1X2 y Más/Menos 2,5), así que las combinadas del mismo partido siguen sin tratarse como
independientes. Las alineaciones aparecen en el informe pero no cambian las probabilidades:
lo que el mercado ya sepa de ellas está en la cuota.
