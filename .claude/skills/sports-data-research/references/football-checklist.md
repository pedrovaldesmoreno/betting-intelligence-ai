# Checklist de fútbol por partido

| Elemento | Origen preferente | Crítico para |
|---|---|---|
| Fecha, hora y estadio | API de calendario | Todo |
| Clasificación y puntos en juego | API | Contexto |
| Forma reciente (últimos 5–10) | Código (resultados) | Modelo |
| Rendimiento local/visitante | Código | Modelo |
| Goles a favor/en contra, xG si hay fuente | Código / fuente con licencia | Modelo |
| Lesiones y sanciones | Web oficial del club, parte médico, competición | Incertidumbre |
| Portero titular | Prensa/club | Goles, BTTS |
| Alineación probable | Prensa seria (status `probable`) | Incertidumbre |
| Días de descanso y partido entre semana | Código (calendario) | Rotaciones |
| Competiciones europeas próximas | Calendario | Rotaciones |
| Contexto (descenso, título, derbi, eliminatoria ida/vuelta) | Clasificación/competición | Contexto |
| Entrenador nuevo | Prensa | Incertidumbre |
| Clima extremo / estado del campo | Servicio meteorológico | Goles |

Para eliminatorias a doble partido, anota el resultado de la ida: cambia los
incentivos y el modelo estándar no lo captura.
