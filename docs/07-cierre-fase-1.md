# 07 · Cierre de la Fase 1

## Archivos creados
- `CLAUDE.md`, `README.md`, `pyproject.toml`, `.gitignore`, `.env.example`, `.claude/settings.json`
- `docs/01` a `06` + `docs/adr/0001` a `0004`
- `.claude/agents/`: `sports-data-researcher`, `quant-reviewer`, `qa-auditor`
- `.claude/skills/`: `accumulator-analysis`, `sports-data-research`, `odds-and-value`
  (con `scripts/odds_math.py`), `probability-modeling`, `risk-assessment`, `model-validation`
- `schemas/`: 4 esquemas JSON · `config/`: `risk_profiles.json`, `markets.json`
- `examples/synthetic/`: `request.json`, `report.json` · `tools/`: `check_project.py`,
  `build_synthetic_example.py` · `tests/`: 34 tests

## Funcionalidades
- Arquitectura documentada y decisiones registradas (ADRs).
- Contratos de datos ejecutables (esquemas validables).
- Perfiles de riesgo cuantitativos y catálogo de mercados con compatibilidad "unknown"
  por defecto para bet365.
- Cálculo determinista de probabilidad implícita, margen, des-margenado
  (multiplicativo, potencia, Shin) y EV, sin dependencias.
- Verificador de coherencia: frontmatter de Skills/subagentes según la documentación
  vigente, enlaces, esquemas, monotonía de perfiles, matemática y etiquetado del ejemplo.

## Tests
`python tools/check_project.py` → 251 comprobaciones, 0 errores, 0 avisos.
`python -m pytest` → 34 tests superados (incluye contraste opcional con `jsonschema` si está instalado).

## Limitaciones
- No hay modelos, datos reales ni CLI `betintel` todavía (Fase 2).
- Umbrales de riesgo sin calibrar (Fase 4).
- Mantenimiento de repositorios medido por fechas de PyPI; la API de GitHub no estaba
  disponible durante la investigación.
- No se ha probado la carga de Skills y subagentes en el Claude Code de Pedro: hay que
  abrir el proyecto y comprobar `/agents` y el menú `/`.

## Siguiente paso recomendado
Fase 2: aprobar numpy, scipy, pandas, statsmodels y pydantic; implementar `odds`,
`models` (Poisson + Dixon-Coles), `engine` y `risk` con datos de football-data.co.uk.
