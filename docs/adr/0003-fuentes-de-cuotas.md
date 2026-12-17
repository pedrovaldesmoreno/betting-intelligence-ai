# ADR-0003 · Fuentes de cuotas

**Estado:** aceptada (2026-12-17)

**Contexto.** bet365 no ofrece API pública. En The Odds API solo existe `bet365_au`
(región AU, plan de pago, AFL/NRL). Los agregadores que afirman ofrecer bet365 gratis
no documentan una licencia de bet365.

**Decisión.**
1. **bet365 en directo:** entrada manual por Pedro (CSV/JSON o formulario), con hora de
   consulta obligatoria. Para combinadas del mismo partido, el precio de "Crear apuesta".
2. **Referencia de mercado:** Pinnacle vía The Odds API (plan gratuito, 500 créditos/mes).
3. **Histórico de bet365:** CSV de football-data.co.uk (apertura y cierre).
4. **Prohibido:** scraping de bet365 o de cualquier web que lo restrinja.

**Consecuencias.** El análisis "en directo" depende de que Pedro copie cuotas; a cambio,
todas las cuotas son verificables. El sistema avisa si una cuota supera la antigüedad
máxima del perfil.
