# 06 · Plan por fases y criterios de aceptación

Cada fase termina con: archivos creados/modificados, funcionalidades, tests y
resultados, limitaciones y siguiente paso. Ninguna fase instala dependencias sin
aprobación previa.

## Fase 1 — Investigación y arquitectura ✅

Entregables: `docs/01–06`, ADRs, `CLAUDE.md`, 3 subagentes, 6 Skills, 4 esquemas,
perfiles de riesgo, catálogo de mercados, ejemplo sintético, verificador de coherencia.

Criterios de aceptación:
- [x] `python tools/check_project.py` termina sin errores.
- [x] `python -m pytest -q` pasa.
- [x] Cada Skill y subagente tiene frontmatter válido según la documentación vigente.
- [x] El ejemplo sintético valida contra los esquemas y está etiquetado `synthetic`.
- [x] Ninguna dependencia instalada.

## Fase 2 — MVP cuantitativo (datos históricos) ✅

Dependencias aprobadas e instaladas: numpy, scipy, pandas, statsmodels, pydantic (+ pytest,
jsonschema para tests). Python 3.12.

Criterios de aceptación:
- [x] Des-margenado: suma 1 (±1e-9) y casos a mano (`test_odds_math.py`, `test_odds_core.py`).
- [x] Matriz de marcadores: masa ≥ 0,999 (truncado a 15 goles); 1X2 suma 1; Más/Menos
      complementarios; doble oportunidad = suma de resultados (`test_markets.py`).
- [x] Dixon-Coles con ρ=0 coincide con un GLM de Poisson de statsmodels (error relativo
      < 1e-3) y recupera parámetros simulados. *Cambio respecto al plan:* el contraste con
      penaltyblog queda pendiente porque no está aprobado instalarlo; el GLM de statsmodels
      es una referencia independiente equivalente para ρ=0.
- [x] Mismo partido: P(Local ∧ Más 2,5) por matriz ≠ producto (test).
- [x] Hándicap asiático: retorno esperado correcto en líneas enteras, medias y de cuarto.
- [x] Motor: respeta nº de selecciones y partidos, cuota mín/máx, mercados y perfil;
      coincide con fuerza bruta; devuelve `[]` con motivo.
- [x] `python -m betintel analyze` produce un informe que valida contra el esquema y pasa QA.
- [x] Cobertura ≥ 85 % en `odds` (88 %), `models` (95–99 %), `engine` (98 %), `risk` (100 %).

## Fase 3 — Datos actuales

Dependencias a aprobar: httpx. Claves gratuitas que Pedro crea: football-data.org,
API-Football, The Odds API (en `.env`, nunca en Git).

Criterios de aceptación:
- Calendario de una fecha real obtenido de API con fuente y hora.
- Cuotas de referencia (Pinnacle) obtenidas y registradas con `retrieved_at`.
- Cuotas de bet365 introducidas manualmente con validación (formato, mercado completo
  para des-margenar, antigüedad).
- `sports-data-researcher` devuelve hechos con fuente/estado; QA rechaza un informe
  con un hecho sin fuente (test con caso preparado).
- Caché local y control de cuota de peticiones (no superar los límites gratuitos).

## Fase 4 — Backtesting y validación ✅ (con resultado negativo para el modelo)

Sin dependencias nuevas (métricas implementadas con numpy).

Criterios de aceptación:
- [x] Walk-forward semanal: cada ajuste solo usa partidos anteriores (test de fuga).
- [x] Métricas por mercado: log loss, Brier, RPS (1X2), log loss y Brier (O/U 2,5), ECE por
      tramos de igual masa para los tres resultados, junto al del mercado.
- [x] Referencias: cierre de Pinnacle y bet365 (multiplicativo y Shin), apertura de bet365 y
      frecuencias base; cada una con su `n` e IC de la diferencia. Desglose por temporada.
- [x] ROI simulado con cuotas previas, IC por bootstrap de partidos, CLV contra el cierre sin
      margen, referencia "apostar a todo" y número de variantes probadas.
- [x] xi elegido en un periodo de validación anterior al test.
- [x] `quant-reviewer` revisó el primer backtest; sus hallazgos se corrigieron.
- [x] Perfiles: puerta de validación en lugar de recalibrar umbrales (ver `docs/05`).

## Fase 5 — Interfaz local

Dependencias a aprobar: streamlit, plotly.

Criterios de aceptación:
- Formulario con todos los parámetros de RF-01 y validación en vivo.
- Vista de candidatas, detalle por selección, fuentes y hora de cada cuota.
- Historial de análisis y comparación entre dos análisis.
- Exportación del informe a Markdown/JSON.
- Aviso visible de que no es asesoramiento ni garantía.

## Fase 6 — Optimización y nuevos deportes

> 2026-12-17: hecha la mejora del modelo de goles (L2, validación de origen móvil, mezcla con
> la apertura). Sigue sin superar al mercado: ver `docs/11-cierre-fase-6.md`.

- Mejorar solo modelos que superen a las referencias en la Fase 4.
- Modelos de córners/tarjetas (p. ej. binomial negativa) con su propia validación antes
  de habilitarlos en `config/markets.json`.
- `SportAdapter` para baloncesto/tenis.
- Revisión de coste de tokens de los subagentes.
