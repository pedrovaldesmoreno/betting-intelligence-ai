# ADR-0002 · Streamlit para la interfaz del MVP

**Estado:** aceptada (2026-12-17)

| Criterio | Streamlit (Python) | Next.js (TypeScript) |
|---|---|---|
| Lenguaje | El mismo que el núcleo | Requiere API intermedia (FastAPI) + frontend |
| Tiempo hasta MVP | Días | Semanas |
| Tablas/gráficos de datos | Nativos (+ Plotly) | Librerías a elegir e integrar |
| Diseño a medida | Limitado | Total |
| Multiusuario/despliegue | Adecuado para uso local | Mejor para producto público |

**Decisión.** Streamlit para las Fases 5–6, app local. El núcleo expone funciones puras
y JSON, así que una futura interfaz Next.js solo necesitaría una capa API.
