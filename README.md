# Betting Intelligence AI

Sistema local y multiagente (Claude Code) para analizar partidos, cuotas y apuestas
combinadas con modelos estadísticos verificables. **No ejecuta apuestas**, no inicia
sesión en casas de apuestas y no promete resultados: estima probabilidades, las compara
con las cuotas y explica la incertidumbre.

> Estado: **Fases 1 y 2 completadas** (arquitectura y MVP cuantitativo con Dixon-Coles,
> motor de combinadas, riesgo, QA y CLI). Guía de uso: [docs/08-uso.md](docs/08-uso.md).
> Plan: [docs/06-plan-por-fases.md](docs/06-plan-por-fases.md).

## Estructura

```
.
├── CLAUDE.md                   Reglas del proyecto para Claude Code
├── .claude/
│   ├── settings.json           Permisos (bloquea .env y webs de bet365; pide confirmación al instalar)
│   ├── agents/                 3 subagentes: sports-data-researcher, quant-reviewer, qa-auditor
│   └── skills/                 6 Skills (ver tabla)
├── docs/                       Requisitos, investigación, arquitectura, datos, riesgo, plan, ADRs
├── schemas/                    Contratos JSON Schema: petición, selección, combinada, informe
├── config/                     Perfiles de riesgo cuantitativos y catálogo de mercados
├── examples/synthetic/         Petición e informe de ejemplo (DATOS SINTÉTICOS)
├── src/betintel/               Núcleo determinista: modelos, cuotas, motor, riesgo, QA, CLI
├── tools/                      Verificador de coherencia y generador del ejemplo
└── tests/                      Tests (pytest)
```

## Skills

| Skill | Agrupa | Uso |
|---|---|---|
| `accumulator-analysis` | orquestación, accumulator-builder, betting-report-generator | `/accumulator-analysis …` (solo manual) |
| `sports-data-research` | sports-data-research, football-match-analysis | La usa el subagente investigador |
| `odds-and-value` | odds-analysis, value-detection | Cuotas, margen, des-margenado, EV (+ script) |
| `probability-modeling` | probability-modeling, correlation-analysis | Modelos y probabilidad conjunta |
| `risk-assessment` | risk-assessment | Perfiles, sensibilidad, stake y límites |
| `model-validation` | historical-backtesting, model-validation | Protocolo de backtesting y métricas |

## Primeros pasos

Requiere Python ≥ 3.11.

```bash
# macOS / Linux
python3 -m venv .venv && source .venv/bin/activate
# Windows (PowerShell): python -m venv .venv ; .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python tools/check_project.py         # coherencia: 0 errores esperados
python -m pytest                      # tests
python -m betintel demo --risk high   # demostración con datos sintéticos
```

Luego abre la carpeta en VS Code y ejecuta `claude`. `/agents` muestra los subagentes y
`/accumulator-analysis` lanza el flujo completo.

## Aviso

Las estimaciones son de un modelo estadístico y pueden estar equivocadas. Un valor
esperado positivo bajo el modelo no implica beneficio. Apuesta solo lo que puedas
permitirte perder. Si el juego deja de ser un entretenimiento, en España puedes pedir
ayuda en [jugarbien.es](https://www.jugarbien.es).
