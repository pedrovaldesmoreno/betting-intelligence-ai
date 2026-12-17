# Ejemplo (DATOS SINTÉTICOS)

Petición: `/accumulator-analysis mañana 2 selecciones cuota 2.5-4 moderado 1X2 y goles`

`AnalysisRequest` resultante y el informe completo de referencia están en
`examples/synthetic/` en la raíz del proyecto:

- `examples/synthetic/request.json`
- `examples/synthetic/report.json`

En el informe de ejemplo, una combinada pasa el perfil moderado y otra se rechaza con
motivo (`min_combo_ev`), para mostrar que el sistema descarta candidatas de cuota alta
sin valor esperado positivo.
