# Modelos

## Poisson independiente (Maher, 1982)
Goles local ~ Poisson(λ), visitante ~ Poisson(μ), con
`log λ = α_local + β_visitante + γ` (ventaja de campo) y `log μ = α_visitante + β_local`.
Ajuste por máxima verosimilitud; restricción de identificabilidad `Σ α = 0`.

## Dixon-Coles (1997)
Poisson + factor τ(i, j; λ, μ, ρ) que corrige 0-0, 1-0, 0-1 y 1-1, y ponderación
temporal `w = exp(−ξ·días)`. ξ se elige por validación temporal (no por ajuste en
muestra). Con ρ = 0 coincide con Poisson independiente (test obligatorio).

## Elo
Rating por equipo, actualización `R' = R + K·(S − E)` con ventaja de campo. Útil como
referencia simple de 1X2 y como variable para regresión logística ordinal. ClubElo
puede servir de referencia externa.

## Regresión logística
Para 1X2 (ordinal) o BTTS con variables simples (diferencia Elo, forma, descanso).
Solo si mejora a Dixon-Coles fuera de muestra.

## xG
Si hay fuente de xG con licencia compatible, sustituir goles por xG (o mezcla) como
entrada de λ/μ. Hoy no hay fuente gratuita y fiable integrada → Fase 6.

## Implementación de contraste
penaltyblog (MIT) implementa Poisson, Dixon-Coles y otros; se usa en un entorno
aislado para comparar parámetros, no como dependencia (ADR-0004).
