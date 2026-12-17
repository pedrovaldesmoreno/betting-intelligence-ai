---
name: sports-data-research
description: Cómo investigar y registrar contexto deportivo verificable de un partido (calendario, forma, local/visitante, goles y xG, lesiones, sanciones, alineaciones probables, descanso, contexto competitivo) con fuente, hora y estado confirmado/probable/no disponible. Úsala al preparar datos de partidos para un análisis o cuando se pregunte por el estado de un equipo.
user-invocable: false
---

# Investigación de datos deportivos

Separa siempre dos tipos de datos:

| Tipo | Ejemplos | Cómo se obtiene |
|---|---|---|
| **Estructurados** | calendario, resultados, clasificación, goles, tiros, córners, tarjetas | Código: `betintel.data` (CSV de football-data.co.uk, APIs gratuitas). Nunca a mano. |
| **No estructurados** | lesiones, sanciones, alineaciones probables, rotaciones, motivación, clima | Investigación web con fuente; este documento. |

## Formato de salida (JSON)

```json
{
  "event_id": "string",
  "match": {"home": "string", "away": "string", "kickoff": "ISO 8601"},
  "facts": [
    {
      "fact_id": "evt-123-f1",
      "category": "injury | suspension | lineup | rest | competition_context | weather | other",
      "team": "home | away | both",
      "statement": "Frase breve y verificable",
      "status": "confirmed | probable | not_available",
      "impact_hint": "attack | defense | goalkeeper | rotation | none",
      "source": {"name": "string", "url": "string"},
      "retrieved_at": "ISO 8601"
    }
  ],
  "critical_gaps": ["Información importante que no se ha podido verificar"],
  "data_origin": "real"
}
```

`impact_hint` es cualitativo: **no** traduzcas hechos a probabilidades; eso lo hace
el modelo (ampliando la incertidumbre cuando hay huecos críticos).

## Procedimiento

1. Para cada partido, recorre la lista de [references/football-checklist.md](references/football-checklist.md).
2. Busca primero en fuentes oficiales; consulta la jerarquía en
   [references/sources.md](references/sources.md).
3. Registra la hora de consulta de cada hecho.
4. Si dos fuentes se contradicen, registra ambas con `probable` y añade un `critical_gap`.

## Comprobaciones de calidad

- [ ] Ningún hecho sin `source.url` y `retrieved_at`.
- [ ] Ningún dato de entrenamiento presentado como actual.
- [ ] Ningún contenido de casas de apuestas ni cuotas.
- [ ] Huecos críticos listados, aunque sea `[]`.
