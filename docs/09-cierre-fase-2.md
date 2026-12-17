# 09 · Cierre de la Fase 2

## Archivos creados o modificados
- Nuevos en `src/betintel/`: `domain.py`, `odds.py`, `schema.py`, `models/dixon_coles.py`,
  `models/markets.py`, `engine.py`, `risk.py`, `qa.py`, `pipeline.py`, `report.py`,
  `synthetic.py`, `cli.py`, `__main__.py`, `data/football_data.py`, `data/inputs.py`.
- Tests nuevos: `test_markets`, `test_dixon_coles`, `test_odds_core`, `test_risk`,
  `test_engine`, `test_inputs`, `test_pipeline`, `test_domain_schema`, `test_cli`.
- Modificados: `tools/check_project.py` (usa `betintel.schema`), Skills
  `accumulator-analysis`, `probability-modeling`, `risk-assessment`, formato de cuotas
  manuales, `qa-auditor`, `CLAUDE.md`, `README.md`, `pyproject.toml`, `docs/06`, `.gitignore`.
- Nuevo: `docs/08-uso.md`.

## Funcionalidades
- Dixon-Coles con ponderación temporal, protección contra fugas (`as_of`), incertidumbre
  por covarianza de parámetros y muestreo reproducible.
- Todos los mercados de goles desde una matriz de marcadores, incluidos hándicap asiático y
  líneas de cuarto mediante retorno esperado.
- "Crear apuesta" del mismo partido: probabilidad conjunta exacta por matriz y precio de la casa.
- Motor con enumeración y poda, orden transparente (EV pesimista → EV → cercanía a la cuota objetivo).
- Perfiles de riesgo aplicados a selección y combinada, sensibilidad, stake plano y límites de pérdidas.
- QA automática con rechazo (matemática, correlación, restricciones, duplicados, frescura,
  lenguaje de promesas).
- CLI: `download`, `fit`, `analyze`, `validate`, `devig`, `demo`.

## Tests
`python -m pytest` → 132 tests superados. Cobertura total 92 % (odds 88 %, models 95–99 %,
engine 98 %, risk 100 %, pipeline 86 %). `tools/check_project.py` → 0 errores.

## Hallazgo importante
Con la incertidumbre real de los parámetros, el intervalo del 90 % de una selección mide
~0,20 de media en la liga sintética (20 equipos, 3 temporadas). Con los umbrales
iniciales, los perfiles conservador y moderado casi nunca encuentran candidatas. Es
coherente con el principio de no forzar apuestas, pero los umbrales y la estimación del
intervalo deben calibrarse en la Fase 4 con datos reales.

## Limitaciones
- Probado con datos reales en el Mac de Pedro: LaLiga 2023/24–2025/26 (1.140 partidos,
  26 equipos, peso efectivo 519), ventaja local 0,293 (×1,34), ρ = 0,011, ajuste en ~6 s.
  Orden de ataque y defensa coherente (Barcelona y Real Madrid arriba). Aún sin análisis
  real con cuotas de bet365.
- Sin contraste con penaltyblog (no aprobado); sustituido por GLM de statsmodels.
- Córners y tarjetas siguen desactivados.
- El calendario y las cuotas se introducen por CSV hasta la Fase 3.
- Sin `mypy`/`ruff` en el entorno: tipado escrito pero no verificado estáticamente.

## Siguiente paso recomendado
Probar con LaLiga real (`download` + `fit`) y un `analyze` con cuotas de bet365 copiadas a
mano; después, Fase 3 (APIs de calendario y cuotas de referencia) o adelantar la Fase 4
(backtesting) para calibrar umbrales antes de usar el sistema con datos reales.
