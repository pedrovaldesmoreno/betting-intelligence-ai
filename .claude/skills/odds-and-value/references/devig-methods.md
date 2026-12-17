# Métodos de des-margenado

| Método | Supuesto | Cuándo |
|---|---|---|
| Multiplicativo | El margen se reparte en proporción a la probabilidad | Por defecto; mercados de 2 opciones con cuotas parecidas |
| Potencia | Margen mayor en las opciones improbables | 1X2 con favorito claro |
| Shin | Existe una fracción de apostantes con información privilegiada | 1X2; suele ser el más preciso en fútbol según la literatura, pero hay que comprobarlo en la Fase 4 |

La Fase 4 elegirá el método por defecto con log loss frente a resultados reales en
datos históricos de football-data.co.uk. Hasta entonces se informa el método usado.
