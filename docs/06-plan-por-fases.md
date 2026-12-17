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

## Fase 2 — MVP cuantitativo (datos históricos)

Dependencias a aprobar: numpy, scipy, pandas, statsmodels, pydantic, pytest.

Alcance: `betintel.domain`, `odds`, `models` (Poisson + Dixon-Coles), `engine`, `risk`,
`qa` básico, `report`, `cli`; lector de CSV de football-data.co.uk; entrada manual de
cuotas en CSV/JSON.

Criterios de aceptación:
- Des-margenado: los métodos devuelven probabilidades que suman 1 (±1e-9) y coinciden
  con casos calculados a mano.
- Matriz de marcadores: suma ≥ 0,999 con truncado a 10 goles; P(1)+P(X)+P(2)=1;
  P(Over 2,5)+P(Under 2,5)=1; doble oportunidad = suma de sus resultados.
- Dixon-Coles con ρ=0 reproduce Poisson independiente; parámetros comparados con
  penaltyblog en un entorno aislado (diferencia < 1e-3 en el mismo conjunto).
- Mismo partido: P(Local ∧ Over 2,5) calculada por matriz ≠ producto, y test que lo verifica.
- Hándicap asiático: pago esperado correcto en líneas enteras, medias y de cuarto.
- Motor: con datos sintéticos, respeta nº de selecciones, nº de partidos, cuota mín/máx,
  mercados permitidos y perfil; devuelve `[]` con motivo cuando nada pasa.
- `python -m betintel analyze --input examples/synthetic/…` produce un informe que valida
  contra `analysis_report.schema.json`.
- Cobertura de tests ≥ 85 % en `odds`, `models`, `engine`, `risk`.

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

## Fase 4 — Backtesting y validación

Dependencias a aprobar: scikit-learn, duckdb (o SQLite sin dependencias).

Criterios de aceptación:
- Walk-forward por jornadas: el modelo de la jornada *t* solo usa datos < *t* (test de fuga).
- Métricas por mercado: Brier, log loss, RPS (1X2), curvas de calibración.
- Referencias: implícita de bet365 al cierre des-margenada, implícita de Pinnacle, y
  "siempre favorito". El informe dice explícitamente si el modelo NO las supera.
- ROI simulado con cuotas de apertura y de cierre por separado, con intervalo bootstrap.
- `quant-reviewer` revisa el informe de backtesting; los perfiles de riesgo se
  recalibran o se documenta por qué no.

## Fase 5 — Interfaz local

Dependencias a aprobar: streamlit, plotly.

Criterios de aceptación:
- Formulario con todos los parámetros de RF-01 y validación en vivo.
- Vista de candidatas, detalle por selección, fuentes y hora de cada cuota.
- Historial de análisis y comparación entre dos análisis.
- Exportación del informe a Markdown/JSON.
- Aviso visible de que no es asesoramiento ni garantía.

## Fase 6 — Optimización y nuevos deportes

- Mejorar solo modelos que superen a las referencias en la Fase 4.
- Modelos de córners/tarjetas (p. ej. binomial negativa) con su propia validación antes
  de habilitarlos en `config/markets.json`.
- `SportAdapter` para baloncesto/tenis.
- Revisión de coste de tokens de los subagentes.
