# 03 · Arquitectura técnica

## 1. Idea central

Un **núcleo determinista en Python** (`betintel`) hace todos los cálculos. Claude Code
aporta lo que el código no puede hacer bien: interpretar la petición, investigar
contexto deportivo no estructurado, revisar críticamente y explicar. Cada número
del informe final es reproducible ejecutando el mismo código con los mismos datos.

```
                    ┌──────────────────────────────────────────────┐
  Pedro ──────────▶ │ ORCHESTRATOR  (sesión principal Claude Code)  │
  (UI Streamlit     │  Skill /accumulator-analysis                  │
   o chat)          └──┬───────────┬──────────────┬─────────────┬───┘
                       │           │              │             │
         ┌─────────────▼──┐  ┌─────▼──────────────▼───┐  ┌──────▼────────┐
         │ sports-data-   │  │  NÚCLEO DETERMINISTA   │  │  qa-auditor    │
         │ researcher     │  │  python -m betintel …  │  │  (subagente,   │
         │ (subagente,    │  │  data → models → odds  │  │  solo lectura, │
         │  web + APIs)   │  │  → engine → risk → qa  │  │  puede vetar)  │
         └──────┬─────────┘  └──────────┬─────────────┘  └──────▲────────┘
                │ contexto con fuentes  │ informe JSON           │
                └──────────────────────▶└────────────────────────┘
                                         ▲
                         quant-reviewer (subagente, Fases 2/4: revisa modelos y backtests)
```

## 2. ¿Agente o código? Decisión por responsabilidad

| Agente del enunciado | Implementación | Motivo |
|---|---|---|
| 1. Orchestrator | **Sesión principal** + Skill `accumulator-analysis` | Interpretar lenguaje natural y resolver inconsistencias requiere un LLM; la validación de parámetros la hace el código (`schemas/analysis_request.schema.json`). |
| 2. Sports Data Researcher | **Subagente** `sports-data-researcher` + lectores de datos en código | Calendario, resultados y estadísticas → código (APIs/CSV). Lesiones, alineaciones probables, contexto competitivo → investigación web con criterio, en contexto aislado para no contaminar la sesión principal. |
| 3. Odds Market Analyst | **Código** (`betintel.odds`) + Skill `odds-and-value` | Probabilidad implícita, margen, des-margenado y EV son fórmulas. El LLM solo ayuda a registrar cuotas manuales de bet365 y a detectar incoherencias. |
| 4. Statistical Modeling | **Código** (`betintel.models`) + Skill `probability-modeling` | Ajuste de Poisson/Dixon-Coles/Elo es matemática; la Skill guía qué modelo usar y cómo comprobarlo. |
| 5. Combination Optimizer | **Código** (`betintel.engine`) | Enumeración con poda, probabilidad conjunta, filtros: totalmente determinista y testeable. |
| 6. Risk Manager | **Código** (`betintel.risk`) + `config/risk_profiles.json` + Skill `risk-assessment` | Umbrales cuantitativos y análisis de sensibilidad. |
| 7. Backtesting & Validation | **Código** (`betintel.backtest`) + **subagente** `quant-reviewer` + Skill `model-validation` | El backtest es código; interpretar sobreajuste, fugas de información y calibración se beneficia de una revisión crítica independiente. |
| 8. Quality Assurance | **Código** (`betintel.qa`, comprobaciones automáticas) + **subagente** `qa-auditor` | Las comprobaciones mecánicas (rangos, antigüedad de cuotas, duplicados) son código; el subagente audita fuentes, coherencia del relato y datos inventados, y puede rechazar. |

Resultado: **3 subagentes y 6 Skills**, en lugar de 8 agentes y 11 Skills.

## 3. Flujo de un análisis

1. **Petición** → el Orchestrator convierte la petición en `AnalysisRequest` y la valida
   contra el esquema (rangos: 2–10 selecciones, `min_odds ≤ target_odds ≤ max_odds`,
   mercados conocidos, perfil de riesgo existente).
2. **Partidos** → `betintel.data` obtiene el calendario de la fecha pedida.
3. **Contexto** → `sports-data-researcher` devuelve, por partido, hechos con fuente y
   estado (`confirmado` / `probable` / `no_disponible`). Si falta información crítica
   (p. ej. alineación), se refleja como incertidumbre, nunca se rellena.
4. **Probabilidades** → `betintel.models` calcula, por partido, la **matriz de
   marcadores** y de ella todos los mercados de goles; mercados sin modelo validado
   (córners, tarjetas) quedan desactivados hasta tener uno (ver §6).
5. **Cuotas** → cuotas de bet365 introducidas por Pedro y/o cuotas de referencia
   (Pinnacle vía The Odds API), cada una con `source` y `retrieved_at`.
6. **Valor** → probabilidad implícita, des-margenado, `edge = p·cuota − 1`, y el mismo
   cálculo con la **cota inferior** de la probabilidad.
7. **Combinadas** → `betintel.engine` enumera candidatas que cumplen restricciones, con
   probabilidad conjunta correcta (§5), y las ordena.
8. **Riesgo** → `betintel.risk` aplica el perfil: umbrales, sensibilidad, stake sugerido
   dentro del presupuesto.
9. **QA** → comprobaciones automáticas + `qa-auditor`. Si rechaza, el Orchestrator
   corrige o devuelve resultado vacío con motivo.
10. **Informe** → `AnalysisReport` (JSON) + Markdown/Streamlit, guardado para comparar
    con análisis posteriores.

## 4. Módulos del núcleo (`src/betintel/`)

| Módulo | Contenido | Fase |
|---|---|---|
| `domain` | Tipos: `AnalysisRequest`, `Selection`, `Combination`, `AnalysisReport`, `RiskProfile` (espejo de `schemas/`) | 2 |
| `odds` | Implícita, overround, des-margenado (multiplicativo, potencia, Shin), EV, antigüedad de cuota | 2 |
| `models` | Poisson independiente, Dixon-Coles, Elo, derivación de mercados desde la matriz de marcadores, intervalos por bootstrap | 2 |
| `engine` | Enumeración con poda, probabilidad conjunta, compatibilidad de mercados, ranking | 2 |
| `risk` | Perfiles, sensibilidad, stake y límites de presupuesto | 2 |
| `qa` | Comprobaciones automáticas del informe | 2–3 |
| `data` | Lectores: football-data.co.uk (CSV), football-data.org, API-Football, The Odds API, cuotas manuales | 2–3 |
| `backtest` | Validación temporal walk-forward, métricas, comparación con referencias | 4 |
| `report` | Informe Markdown/JSON y persistencia | 2 |
| `cli` | `python -m betintel analyze|backtest|validate …` | 2 |
| `ui/` (fuera del paquete) | App Streamlit | 5 |

`betintel` se diseña con un registro de deportes (`SportAdapter`: mercados soportados,
modelo de marcador, parámetros) para añadir baloncesto o tenis sin tocar el motor.

## 5. Correlación y probabilidad conjunta

- **Partidos distintos:** se asume independencia entre partidos (supuesto declarado en el
  informe). Probabilidad conjunta = producto.
- **Mismo partido:** la probabilidad conjunta se calcula **sumando sobre la matriz de
  marcadores** las celdas donde *todas* las selecciones ganan. Ejemplo: "Local gana" y
  "Más de 2,5" se evalúan juntas, no multiplicadas. Esto captura la correlación de los
  mercados de goles sin aproximaciones.
- **Mercados fuera de la matriz** (córners, tarjetas): no se combinan en el mismo
  partido hasta tener un modelo conjunto validado.
- **Hándicap asiático** con resultados de devolución (push) o medio ganado: se modela
  como variable con pagos parciales; el EV usa el pago esperado, no una probabilidad binaria.
- **Cuota de mismo partido:** bet365 calcula el precio de "Crear apuesta" con su propio
  ajuste por correlación. El sistema **no** multiplica cuotas del mismo partido: exige el
  precio que Pedro vea en bet365. Sin ese precio, la combinación se marca como
  `same_match_price_missing` y no se presenta como candidata.
- **Compatibilidad:** `config/markets.json` indica qué mercados pueden ir en el mismo
  partido según lo verificado; por defecto, `unknown` ⇒ requiere confirmación manual.

## 6. Incertidumbre

Cada probabilidad lleva un intervalo (`p_low`, `p_high`) obtenido por bootstrap
paramétrico de los parámetros del modelo, ampliado cuando el contexto tiene
`no_disponible` críticos. Las decisiones de riesgo usan `p_low`, no la estimación central.

## 7. Trazabilidad

Cada informe guarda: versión del código (commit), parámetros, perfil de riesgo,
fuentes con marca de tiempo, versión y fecha de ajuste del modelo, y semilla aleatoria.

## 8. Lo que el sistema NO hace

Apostar, iniciar sesión en casas de apuestas, gestionar depósitos, hacer scraping de
bet365, recomendar subir stake tras pérdidas o presentar beneficios como seguros.
