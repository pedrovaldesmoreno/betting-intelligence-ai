# 01 · Requisitos

Resumen operativo del encargo original. Cada requisito tiene un identificador que se
cita en el plan por fases y en los tests.

## Funcionales

| ID | Requisito |
|---|---|
| RF-01 | Parámetros: deporte (fútbol; arquitectura multideporte), fecha (hoy, mañana, próximos días, fecha concreta), nº de selecciones (2–10), nº de partidos, cuota mínima/máxima/objetivo, perfil de riesgo (conservador, moderado, alto, personalizado), mercados permitidos/excluidos. |
| RF-02 | Perfiles de riesgo definidos por métricas cuantitativas (`config/risk_profiles.json`). |
| RF-03 | Mercados: 1X2, doble oportunidad, más/menos goles, ambos marcan, hándicap asiático, goles de equipo, córners, tarjetas y otros verificables (`config/markets.json`). |
| RF-04 | Distinguir combinadas entre partidos distintos y del mismo partido; no asumir que bet365 permite cualquier combinación. |
| RF-05 | Cada selección con los campos de `schemas/selection.schema.json`. |
| RF-06 | Comparar varias combinadas candidatas y permitir resultado vacío con motivo. |
| RF-07 | Informe: resumen, tabla por combinada, cuota total, probabilidad conjunta, EV, incertidumbre, riesgos, motivos, comparativa y validación (`schemas/analysis_report.schema.json`). |
| RF-08 | Backtesting con validación temporal, Brier, log loss, ROI y referencias simples. |
| RF-09 | Interfaz local para parámetros, resultados, métricas, fuentes e historial. |
| RF-10 | Presupuesto y límites de pérdida definidos por el usuario. |

## No funcionales / restricciones

| ID | Restricción |
|---|---|
| RN-01 | No ejecutar apuestas, no iniciar sesión en casas, no gestionar depósitos/retiradas. |
| RN-02 | No inventar datos, cuotas ni fuentes. Cuotas de bet365 solo por vía autorizada o entrada manual. |
| RN-03 | Nada de scraping que eluda restricciones, CAPTCHAs o condiciones de uso. |
| RN-04 | Cuotas con fuente y marca de tiempo; advertir de su antigüedad. |
| RN-05 | No tratar como independientes selecciones correlacionadas. |
| RN-06 | No usar modelos sin evaluar su calidad; no confundir histórico con rentabilidad futura. |
| RN-07 | Sin martingala, recuperación de pérdidas ni aumentos automáticos de stake. |
| RN-08 | Datos sintéticos solo en demos/tests y etiquetados. |
| RN-09 | Herramientas gratuitas o con plan gratuito; no se asumen claves de pago. |
| RN-10 | Instalación de dependencias y ejecución de scripts externos con aprobación previa. |
| RN-11 | Código modular, tipado, documentado y probado; versionado con Git. |
