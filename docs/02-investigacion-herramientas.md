# 02 · Investigación de herramientas, datos y documentación

Fecha de la investigación: 2026-12-17. Versiones, fechas y licencias comprobadas en
PyPI (`pypi.org/pypi/<paquete>/json`) y, cuando PyPI no declaraba licencia, en el
fichero de licencia del propio paquete. **Nada se ha instalado todavía.**

> Limitación: la API de GitHub no estaba accesible desde el entorno de investigación,
> así que "mantenido" se mide por la fecha de la última versión publicada en PyPI, no
> por la actividad del repositorio. Conviene revisarlo de nuevo antes de instalar.

## 1. Documentación oficial de Claude Code (vigente)

| Tema | Hallazgo clave | Fuente |
|---|---|---|
| Skills | Carpeta `.claude/skills/<nombre>/SKILL.md` (proyecto) o `~/.claude/skills/` (personal). Frontmatter YAML: `name`, `description` (+ `when_to_use`), `disable-model-invocation`, `user-invocable`, `allowed-tools`, `context: fork`, `agent`, `paths`, `arguments`… La descripción decide la activación automática; se trunca a 1 536 caracteres. Cuerpo < 500 líneas; el detalle va en ficheros de apoyo enlazados. Los scripts se ejecutan, no se cargan en contexto. `$ARGUMENTS`, `${CLAUDE_SKILL_DIR}`. | [code.claude.com/docs/en/skills](https://code.claude.com/docs/en/skills) |
| Subagentes | Ficheros Markdown en `.claude/agents/`. Obligatorios `name` y `description`; opcionales `tools`, `disallowedTools`, `model`, `skills` (precarga Skills completas), `permissionMode`, `maxTurns`, `memory`… Contexto propio y aislado. Pueden anidarse hasta 3 niveles (se evita quitando `Agent` de `tools`). | [code.claude.com/docs/en/sub-agents](https://code.claude.com/docs/en/sub-agents) |
| Comandos heredados | `.claude/commands/*.md` sigue funcionando, pero las Skills los sustituyen. Usamos solo Skills. | idem Skills |

**Conclusión:** los subagentes nativos + Skills cubren la orquestación. No hace falta
LangGraph, CrewAI, AutoGen ni similares (ver ADR-0001).

## 2. Bibliotecas Python

| Herramienta | Qué hace | Repositorio | Última versión | Licencia | Dependencias relevantes | Coste | Pros / contras | ¿Incorporar? |
|---|---|---|---|---|---|---|---|---|
| **numpy / scipy** | Álgebra, distribuciones (Poisson), optimización (MLE) | github.com/numpy/numpy, github.com/scipy/scipy | 2.5.5 (2026-11-15) / 1.18.1 (2026-08-21) | BSD-3 | — | Gratis | Estándar; base de todo | **Sí (Fase 2)** |
| **pandas** | Tablas de partidos y cuotas | github.com/pandas-dev/pandas | 3.1.2 (2026-11-30) | BSD-3 | numpy | Gratis | Estándar | **Sí (Fase 2)** |
| **statsmodels** | GLM Poisson, regresión logística con IC | github.com/statsmodels/statsmodels | 0.15.0 (2026-08-27) | BSD-3 | numpy, scipy, pandas | Gratis | Errores estándar e intervalos "gratis" | **Sí (Fase 2)** |
| **scikit-learn** | Calibración (isotónica/Platt), métricas, CV temporal (`TimeSeriesSplit`) | github.com/scikit-learn/scikit-learn | 1.10.0 (2026-12-09) | BSD-3 | numpy, scipy | Gratis | Sólido; ML solo si hay datos | **Sí (Fase 4)**, solo calibración/métricas al principio |
| **penaltyblog** | Modelos de fútbol (Poisson, Dixon-Coles, bivariante, Weibull…), ratings, des-margenado de cuotas, scrapers | github.com/martineastwood/penaltyblog | 1.13.2 (2026-11-23) | MIT (fichero `LICENCE`) | Muchas: cython, plotly, kaleido, ipywidgets, lxml, statsbombpy, `wrapper-tls-requests`… | Gratis | Implementaciones probadas útiles como **referencia y contraste**; dependencias pesadas, y algunos scrapers acceden a webs de terceros | **Como referencia de validación**, no como dependencia del núcleo. Implementamos Poisson/Dixon-Coles propios (~200 líneas) y comparamos resultados con penaltyblog en un entorno aparte. |
| **soccerdata** | Descarga unificada de football-data.co.uk, FBref, Understat, ClubElo, ESPN, SofaScore… | github.com/probberechts/soccerdata | 2026.43.0 (2026-10-19) | Apache-2.0 | pandas, requests, navegador para algunas fuentes | Gratis | Muy mantenida; pero varias fuentes son scraping de webs con condiciones propias | **Opcional (Fase 3)**, solo sus lectores de fuentes con descarga permitida (football-data.co.uk, ClubElo) |
| **statsbombpy** + StatsBomb Open Data | Datos de eventos gratuitos (competiciones seleccionadas) | github.com/statsbomb/statsbombpy | 1.22.0 (2026-07-30) | Paquete sin licencia declarada; datos bajo acuerdo de uso propio de StatsBomb | pandas, requests | Gratis con atribución | Útil para investigar xG; cobertura limitada y no actual | **No por ahora** (Fase 6, investigación) |
| **understatapi** | Cliente de Understat (xG) | github.com/collinb9/understatAPI | 0.7.1 (2026-02-21) | MIT | Fija versiones antiguas (`urllib3==1.26.5`, `idna==2.10`) | Gratis | Scraping de una web; dependencias fijadas y viejas | **No** |
| **socceraction** | Valoración de acciones (VAEP/xT) | github.com/ML-KULeuven/socceraction | 1.5.3 (2024-08-15) | MIT | Python < 3.13 | Gratis | Sin versiones desde 2024; no aporta a mercados de apuestas | **No** |
| **PuLP / OR-Tools** | Optimización entera | github.com/coin-or/pulp, github.com/google/or-tools | 4.3.1 / 9.15 | MIT / Apache-2.0 | solver CBC | Gratis | Innecesario: con ≤ 10 selecciones y poda, la enumeración exacta es viable y auditable | **No** (reconsiderar si el espacio crece) |
| **pydantic** | Validación de modelos de datos | github.com/pydantic/pydantic | 2.14.4 (2026-11-19) | MIT | pydantic-core | Gratis | Valida entradas del usuario y de APIs | **Sí (Fase 2)** |
| **httpx** | Cliente HTTP con timeouts | github.com/encode/httpx | 0.29.0 (2026-11-26) | BSD-3 | — | Gratis | — | **Sí (Fase 3)** |
| **duckdb** | Base analítica local en un fichero | github.com/duckdb/duckdb-python | 2.0.1 (2026-11-20) | MIT | — | Gratis | Histórico de análisis y comparaciones sin servidor | **Sí (Fase 4/5)**; SQLite como alternativa sin dependencias |
| **streamlit** | Interfaz web local en Python | github.com/streamlit/streamlit | 1.68.0 (2026-12-01) | Apache-2.0 | tornado, pyarrow… | Gratis | Un solo lenguaje con el motor | **Sí (Fase 5)**, ver ADR-0002 |
| **plotly** | Gráficos interactivos | github.com/plotly/plotly.py | 7.2.0 (2026-11-24) | MIT | narwhals | Gratis | Se integra con Streamlit | **Sí (Fase 5)** |
| **pytest** | Tests | github.com/pytest-dev/pytest | 9.2.0 (2026-10-27) | MIT | — | Gratis | — | **Sí (ya en Fase 1)** |
| **mlflow** | Registro de experimentos | github.com/mlflow/mlflow | 3.18.2 | Apache-2.0 | Muy pesada | Gratis | Excesivo para el tamaño del proyecto | **No**; registro propio en JSON/DuckDB |

**Frameworks de backtesting genéricos** (backtrader, vectorbt, zipline…) están
diseñados para series de precios financieros, no para mercados discretos con
liquidación por evento. **No se recomiendan**: un backtester de apuestas con
validación temporal es ~300 líneas y totalmente auditable.

## 3. Fuentes de datos deportivos

| Fuente | Qué aporta | Acceso | Coste / límites | Recomendación |
|---|---|---|---|---|
| **football-data.co.uk** | CSV históricos por liga y temporada: resultados, tiros, córners (`HC`,`AC`), tarjetas (`HY`,`AY`,`HR`,`AR`) y **cuotas históricas de bet365** de apertura (`B365H/D/A`, `B365>2.5`, `B365AHH`…) y de cierre (`B365CH/CD/CA`…), más Pinnacle y medias de mercado | Descarga directa de CSV gratuitos desde la web | Gratis | **Fuente principal de la Fase 2 y del backtesting.** Es la única forma legítima y gratuita de tener cuotas de bet365, aunque sean históricas. |
| **football-data.org** (API v4) | Calendario, resultados, clasificaciones (competiciones principales) | API con clave gratuita | Plan gratuito: 10 peticiones/min ([policies](https://docs.football-data.org/general/v4/policies.html)) | **Sí (Fase 3)** para calendario y resultados actuales |
| **API-Football** (api-sports.io) | Calendario, alineaciones, lesiones, estadísticas, cuotas prepartido de varias casas | API con clave gratuita | 100 peticiones/día; temporadas limitadas en el plan gratuito ([pricing](https://www.api-football.com/pricing)) | **Sí (Fase 3)** para lesiones/alineaciones; verificar qué casas y temporadas incluye antes de depender de ella |
| **ClubElo** (clubelo.com) | Ratings Elo diarios de clubes europeos | CSV público | Gratis (condiciones de uso no verificadas aún) | **Sí (Fase 2/4)** como modelo de referencia, tras revisar sus condiciones |
| FBref / Understat / SofaScore | xG y estadísticas avanzadas | Webs sin API oficial; condiciones restrictivas | — | **No** de forma automatizada |

## 4. Fuentes de cuotas actuales

| Fuente | bet365 | Plan gratuito | Notas | Recomendación |
|---|---|---|---|---|
| **The Odds API** (the-odds-api.com) | Solo `bet365_au`, región AU, de pago y para AFL/NRL ([lista de casas](https://the-odds-api.com/sports-odds-data/bookmaker-apis.html)) | 500 créditos/mes; 1X2 (`h2h`), hándicap (`spreads`), totales (`totals`) | Incluye **Pinnacle** (`pinnacle`, región EU), la referencia "sharp" del mercado | **Sí (Fase 3)** como cuota de referencia y para medir el margen |
| API-Football `odds` | Depende del plan; no verificado | 100 peticiones/día | Actualización poco frecuente en planes bajos | Complementaria; verificar |
| Agregadores que afirman tener bet365 gratis (odds-api.io, OddsPapi…) | Afirman cubrirlo | Variable | No está claro cómo obtienen los datos de bet365 ni si bet365 lo autoriza | **No**, salvo que documenten una licencia con bet365 |
| **Entrada manual del usuario** | Sí | — | Pedro copia las cuotas de bet365 con su hora de consulta; el sistema marca su antigüedad | **Vía oficial para bet365 en el MVP** |

**Decisión:** ver ADR-0003. bet365 en directo = entrada manual. Referencia de mercado
= Pinnacle vía The Odds API. Histórico de bet365 = football-data.co.uk.

## 5. Visualización e interfaz

Streamlit + Plotly (ver ADR-0002 para la comparación con Next.js).

## 6. MCP

No se necesita ningún servidor MCP en las fases 1–2. En la Fase 3 se valorará
envolver los proveedores de datos como herramientas MCP solo si los subagentes los
consultan directamente; mientras tanto, los scripts Python bastan y son más fáciles
de probar.
