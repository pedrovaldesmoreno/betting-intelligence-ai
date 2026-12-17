# 04 · Modelo de datos

Los contratos viven en `schemas/` (JSON Schema 2020-12) y son la fuente de verdad. En
la Fase 2 se generarán los tipos `pydantic` equivalentes en `betintel.domain` y un test
comprobará que ambos coinciden.

| Esquema | Uso |
|---|---|
| `analysis_request.schema.json` | Parámetros del usuario (RF-01, RF-10) |
| `selection.schema.json` | Selección individual con cuota, fuente, hora, probabilidades e intervalo (RF-05) |
| `combination.schema.json` | Combinada candidata con cuota total, probabilidad conjunta, EV, sensibilidad y motivos (RF-06) |
| `analysis_report.schema.json` | Informe completo, auditable, que admite `candidates: []` con `empty_reason` (RF-07) |

## Definiciones (las usa todo el sistema)

- **Probabilidad implícita:** `q = 1 / cuota`.
- **Overround del mercado:** `Σ q_i − 1` sobre un mercado completo (p. ej. 1X2).
- **Implícita sin margen:** des-margenado multiplicativo `q_i / Σ q_j` (por defecto);
  potencia y Shin como alternativas, comparadas en la Fase 4.
- **Edge / EV por unidad:** `EV = p · cuota − 1`. `edge_low` usa `p_low`.
- **Probabilidad conjunta:** producto entre partidos distintos; matriz de marcadores
  dentro del mismo partido (ver `03-arquitectura.md` §5).
- **Sensibilidad:** EV recalculado con cada probabilidad −2 puntos, y la reducción
  relativa uniforme que lleva el EV a 0: `1 − (1/(cuota_total · p_conj))^(1/n)`
  cuando las patas son independientes.
- **Antigüedad de cuota:** `ahora − odds_retrieved_at`, comparada con
  `max_odds_age_minutes` del perfil.

## Campos de origen

`data_origin` es obligatorio en peticiones, selecciones e informes: `real` o
`synthetic`. Un informe `real` no puede contener selecciones `synthetic` (lo comprueba
`betintel.qa` y, desde ya, `tools/check_project.py` en los ejemplos).
