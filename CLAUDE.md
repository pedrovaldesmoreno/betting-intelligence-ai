# Betting Intelligence AI — instrucciones para Claude Code

Sistema local de análisis cuantitativo de partidos, cuotas y apuestas combinadas.
**Nunca** ejecuta apuestas, inicia sesión en casas de apuestas ni gestiona dinero.

## Principios no negociables

1. **Los números los calcula el código, no el modelo de lenguaje.** Probabilidades,
   cuotas implícitas, márgenes, valor esperado, probabilidad conjunta, métricas de
   riesgo y de validación salen siempre de `src/betintel/` (o de los scripts de las
   Skills). Si el cálculo no existe todavía, dilo; no lo estimes "a ojo".
2. **Nada inventado.** Ningún partido, lesión, alineación ni cuota puede aparecer en
   un análisis real sin fuente y marca de tiempo. Lo que no se sabe se marca como
   `no_disponible`.
3. **Cuotas de bet365:** no hay API autorizada gratuita. Se usan (a) cuotas que el
   usuario introduce manualmente, con hora de consulta, o (b) otras casas
   identificadas por su nombre. Prohibido el scraping de bet365 y eludir CAPTCHAs,
   inicios de sesión o condiciones de uso de cualquier web.
4. **Datos sintéticos** solo en `examples/synthetic/` y tests, siempre con
   `"data_origin": "synthetic"`. Nunca se mezclan con un análisis real.
5. **Correlación:** selecciones del mismo partido nunca se multiplican como
   independientes; su probabilidad conjunta sale de la matriz de marcadores del
   partido (ver `docs/03-arquitectura.md` §5). Su cuota conjunta tampoco es el
   producto de cuotas: requiere el precio "Crear apuesta" introducido por el usuario.
6. **Resultado vacío es un resultado válido.** Si ninguna combinada supera los
   umbrales del perfil de riesgo, se devuelve lista vacía y el motivo.
7. **Sin promesas.** Nada de "apuesta segura", "garantizado" ni proyecciones de
   beneficio. Sin martingala, recuperación de pérdidas ni subidas automáticas de stake.

## Cómo se orquesta

- La sesión principal es el **Orchestrator**. El flujo completo está en la Skill
  `/accumulator-analysis`.
- Subagentes (en `.claude/agents/`): `sports-data-researcher` (contexto deportivo
  verificable), `quant-reviewer` (revisión de modelos y backtests) y `qa-auditor`
  (auditoría final, puede rechazar). El resto de "agentes" del diseño son módulos de
  código deterministas: ver la tabla en `docs/03-arquitectura.md` §2.
- Contratos de datos: `schemas/*.schema.json`. Perfiles de riesgo: `config/risk_profiles.json`.
  Catálogo de mercados: `config/markets.json`.

## Comandos

```bash
python tools/check_project.py      # coherencia de agentes, Skills, esquemas y config
python -m pytest -q                # tests
python -m betintel demo            # demostración con datos sintéticos
python -m betintel --help          # download, fit, analyze, validate, backtest, backtest-sharp, odds-snapshot, devig, demo
```

## Convenciones de código

- Python ≥ 3.11, tipado estricto (`from __future__ import annotations`, `mypy --strict` como objetivo).
- Funciones puras para la matemática; E/S (APIs, ficheros) aislada en `betintel.data`.
- Cada función numérica nueva llega con tests que incluyen un caso calculado a mano.
- Cuotas en formato decimal europeo. Probabilidades en [0, 1]. Horas en ISO 8601 con zona.
- Antes de instalar una dependencia nueva o ejecutar un script descargado: explicar
  finalidad, licencia y mantenimiento, y pedir aprobación a Pedro.
- Documentación y mensajes al usuario en español; identificadores de código en inglés.

## Fase actual

Fases 1, 2, 4 (backtesting) y 6 (mejora del modelo) completadas. Uso: `docs/08-uso.md`. Veredicto: el modelo no supera al mercado (`docs/11-cierre-fase-6.md`).
Fase 3 en curso: modo mercado (`probability_source=market`) con cuotas actuales (`betintel odds-snapshot`) y contexto con alineaciones. Plan en `docs/06-plan-por-fases.md`.
