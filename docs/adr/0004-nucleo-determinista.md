# ADR-0004 · Núcleo matemático propio y verificable

**Estado:** aceptada (2026-12-17)

**Decisión.** Implementar Poisson, Dixon-Coles, Elo, des-margenado y motor de
combinadas en `betintel` con numpy/scipy, y usar penaltyblog (MIT) solo como
implementación de contraste en un entorno aislado.

**Motivo.** penaltyblog arrastra muchas dependencias (cython, kaleido, ipywidgets,
scrapers con `wrapper-tls-requests`…) y el núcleo necesita poco código. Una
implementación propia pequeña es más fácil de auditar y testear, y la comparación con
penaltyblog detecta errores.
