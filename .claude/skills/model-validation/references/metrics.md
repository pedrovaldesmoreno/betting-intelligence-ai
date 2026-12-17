# Métricas

Sea p la probabilidad predicha y y ∈ {0,1} el resultado (multiclase: vectores).

| Métrica | Fórmula | Notas |
|---|---|---|
| Brier (binario) | media de (p − y)² | Menor es mejor |
| Brier (multiclase) | media de Σ_k (p_k − y_k)² | 1X2 |
| Log loss | −media de Σ_k y_k·log p_k | Recortar p a [1e-15, 1−1e-15] |
| RPS | (1/(K−1))·Σ_{k<K} (Σ_{i≤k} (p_i − y_i))² | Ordinal; estándar en 1X2 |
| Calibración | Curva por deciles + ECE | Diagrama de fiabilidad |
| ROI | Σ beneficio / Σ stake | Con IC bootstrap 95 % |
| CLV | cuota tomada / cuota de cierre − 1 | Indicador de calidad, no de beneficio |
| Máxima caída | Peor caída de la curva de bankroll simulada | Riesgo |
