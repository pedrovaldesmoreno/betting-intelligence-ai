# ADR-0001 · Subagentes y Skills nativos de Claude Code, sin framework multiagente

**Estado:** aceptada (2026-12-17)

**Contexto.** El encargo propone 8 agentes. LangGraph, CrewAI o AutoGen añadirían
dependencias, otro runtime y claves de API propias.

**Decisión.** Usar la sesión principal como Orchestrator, 3 subagentes nativos
(`.claude/agents/`) y 6 Skills (`.claude/skills/`). Los "agentes" cuyo trabajo es
cálculo (cuotas, modelos, optimizador, riesgo, backtest) son módulos Python.

**Consecuencias.** Menos piezas y coste de tokens; cálculos reproducibles y testeables.
Si en el futuro se necesita ejecución desatendida fuera de Claude Code, el núcleo
Python ya es independiente y se podría invocar desde el Agent SDK.
