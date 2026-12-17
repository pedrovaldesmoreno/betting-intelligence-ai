"""Pipeline de análisis: petición + modelo + calendario + cuotas (+ contexto) → informe.

Todo es determinista dada la semilla. Ver docs/03-arquitectura.md §3.
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from betintel import __version__, engine, odds, qa, risk
from betintel.data.inputs import Fixture, MatchContext, OddsQuote
from betintel.domain import (
    AnalysisReport, AnalysisRequest, Combination, ContextFact, MatchContextReport, MatchTeams, Provenance, QAResult,
    Selection,
    Sensitivity, Source, Summary, Validation,
)
from betintel.models.dixon_coles import DixonColesModel
from betintel.models.market_implied import fit_market_matrix
from betintel.models.markets import MARKET_PICKS, Leg, effective_prob, joint_effective_prob

ROOT = Path(__file__).resolve().parents[2]
MARKETS_PATH = ROOT / "config" / "markets.json"
VALIDATION_PATH = ROOT / "config" / "model_validation.json"
GAP_WIDENING = 0.03       # puntos de probabilidad por hueco crítico del researcher
MAX_GAP_WIDENING = 0.10
PREFERRED_BOOKMAKER = "bet365"
DISCLAIMER_REAL = ("Estimaciones de un modelo estadístico, no predicciones seguras. Un valor esperado "
                   "positivo bajo el modelo no implica beneficio. No es asesoramiento.")
DISCLAIMER_SYNTHETIC = "DATOS SINTÉTICOS – DEMOSTRACIÓN. " + DISCLAIMER_REAL


@dataclass
class LegEval:
    selection: Selection
    quote: OddsQuote
    leg: Leg
    samples: np.ndarray
    eligible_reasons: list[str]


def enabled_markets(path: Path = MARKETS_PATH) -> dict[str, dict[str, Any]]:
    cfg = json.loads(path.read_text(encoding="utf-8"))["sports"]["football"]["markets"]
    return {k: v for k, v in cfg.items() if v["mvp_status"] == "enabled"}


def model_validation_status(path: Path = VALIDATION_PATH) -> dict[str, Any]:
    """Último veredicto del backtesting (``betintel backtest --save-status``)."""
    if not path.exists():
        return {"status": "not_validated", "verdict": "No hay backtest registrado para el modelo."}
    return json.loads(path.read_text(encoding="utf-8"))


def validation_for_model(meta: dict[str, Any], validation: dict[str, Any]) -> dict[str, Any]:
    """El veredicto solo vale para el modelo validado: mismo ``xi`` y fuentes incluidas en las del backtest.

    Si el modelo cargado no coincide, su estado es ``not_validated`` (nunca se hereda un veredicto ajeno).
    """
    if validation.get("status") != "beats_market":
        return validation
    problems: list[str] = []
    if validation.get("model", "dixon_coles") != "dixon_coles":
        problems.append(f"el veredicto es del modelo {validation.get('model')}, no de Dixon-Coles solo")
    v_l2, m_l2 = float(validation.get("l2", 0.0)), float(meta.get("l2", 0.0))
    if abs(v_l2 - m_l2) > 1e-12:
        problems.append(f"l2 del modelo {m_l2} distinto del validado {v_l2}")
    v_xi, m_xi = validation.get("xi"), meta.get("xi")
    if v_xi is None or m_xi is None or abs(float(v_xi) - float(m_xi)) > 1e-12:
        problems.append(f"xi del modelo {m_xi} distinto del validado {v_xi}")
    v_src, m_src = set(validation.get("sources", [])), set(meta.get("sources", []))
    if not m_src or not m_src <= v_src:
        problems.append(f"fuentes del modelo {sorted(m_src)} no incluidas en las validadas {sorted(v_src)}")
    if not problems:
        return validation
    return {**validation, "status": "not_validated",
            "verdict": "El modelo cargado no es el validado: " + "; ".join(problems) + "."}


def date_window(req: AnalysisRequest, now: datetime) -> tuple[date, date]:
    tz = ZoneInfo(req.date_range.timezone)
    today = now.astimezone(tz).date()
    p = req.date_range.preset
    if p == "today":
        return today, today
    if p == "tomorrow":
        return today + timedelta(days=1), today + timedelta(days=1)
    if p == "next_days":
        return today, today + timedelta(days=(req.date_range.days or 1) - 1)
    assert req.date_range.start and req.date_range.end
    return req.date_range.start, req.date_range.end


def _code_version() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                             text=True, timeout=5, check=True).stdout.strip()
        return f"{__version__}+{sha}"
    except (OSError, subprocess.SubprocessError):
        return __version__


def _r(x: float) -> float:
    return round(float(x), 6)


def _pick_quotes(quotes: list[OddsQuote]) -> list[OddsQuote]:
    """Una cuota por selección: bet365 si existe; si no, la más alta (fuente indicada)."""
    best: dict[tuple[Any, ...], OddsQuote] = {}
    for q in quotes:
        k = (q.event_id, q.market, q.line, q.pick)
        cur = best.get(k)
        if cur is None:
            best[k] = q
        elif (q.bookmaker == PREFERRED_BOOKMAKER) != (cur.bookmaker == PREFERRED_BOOKMAKER):
            best[k] = q if q.bookmaker == PREFERRED_BOOKMAKER else cur
        elif q.odds > cur.odds:
            best[k] = q
    return list(best.values())


def _fair_probs(quotes: list[OddsQuote]) -> dict[tuple[Any, ...], float]:
    """Implícitas sin margen (multiplicativo) para mercados completos de una misma casa."""
    groups: dict[tuple[Any, ...], dict[str, OddsQuote]] = defaultdict(dict)
    for q in quotes:
        side = q.pick.split("_")[0] if q.market == "team_total_goals" else ""
        groups[(q.event_id, q.market, q.line, q.bookmaker, side)][q.pick] = q
    out: dict[tuple[Any, ...], float] = {}
    for (ev, market, line, book, side), picks in groups.items():
        expected = [p for p in MARKET_PICKS[market] if not side or p.startswith(side)]
        if set(picks) == set(expected):
            fair = odds.devig_multiplicative([picks[p].odds for p in expected])
            for p, f in zip(expected, fair):
                out[(ev, market, line, p, book)] = f
    return out


MARKET_DEVIG = ("multiplicative", "shin", "power")


def market_matrices(event_id: str, quotes: list[OddsQuote], books: list[str]
                    ) -> tuple[np.ndarray, list[np.ndarray], dict[str, Any]] | None:
    """Matriz central y variantes (casa × método de des-margenado) desde las casas de referencia.

    Usa el 1X2 completo y, si existe, el Más/Menos 2,5 de la misma casa. Central = media de las
    probabilidades multiplicativas de todas las casas de referencia disponibles.
    """
    by_book: dict[str, dict[tuple[str, float | None, str], float]] = defaultdict(dict)
    times: list[datetime] = []
    for q in quotes:
        if q.event_id == event_id and q.bookmaker in books and q.bet_builder_group is None:
            by_book[q.bookmaker][(q.market, q.line, q.pick)] = q.odds
            times.append(q.retrieved_at)
    fits: list[tuple[str, str, Any]] = []
    central_1x2, central_ou = [], []
    for book, d in by_book.items():
        x = [d.get(("match_result", None, p)) for p in ("home", "draw", "away")]
        if None in x:
            continue
        ou = [d.get(("total_goals", 2.5, p)) for p in ("over", "under")]
        for method in MARKET_DEVIG:
            p1 = odds.DEVIG_METHODS[method]([float(v) for v in x])  # type: ignore[arg-type]
            po = None if None in ou else odds.DEVIG_METHODS[method]([float(v) for v in ou])[0]  # type: ignore[arg-type]
            fits.append((book, method, fit_market_matrix(tuple(p1), po)))  # type: ignore[arg-type]
            if method == "multiplicative":
                central_1x2.append(p1)
                if po is not None:
                    central_ou.append(po)
    if not fits:
        return None
    c1 = np.mean(np.asarray(central_1x2, dtype=float), axis=0)
    c1 = c1 / c1.sum()
    central = fit_market_matrix((float(c1[0]), float(c1[1]), float(c1[2])),
                                float(np.mean(central_ou)) if central_ou else None)
    info = {"books": sorted({b for b, _, _ in fits}), "with_over_under": bool(central_ou),
            "lambda": central.lam, "mu": central.mu, "rho": central.rho, "fit_error": central.max_abs_error,
            "oldest": min(times), "newest": max(times)}
    return central.matrix, [f.matrix for _, _, f in fits], info


def analyze(
    request: AnalysisRequest,
    model: DixonColesModel | None,
    fixtures: list[Fixture],
    quotes: list[OddsQuote],
    context: dict[str, MatchContext] | None = None,
    now: datetime | None = None,
    n_samples: int = 300,
    seed: int = 20261217,
    report_id: str | None = None,
) -> AnalysisReport:
    now = now or datetime.now(ZoneInfo("UTC"))
    if now.tzinfo is None:
        raise ValueError("now debe incluir zona horaria")
    context = context or {}
    profile = risk.get_profile(request.risk_profile, request.custom_risk)
    markets_cfg = enabled_markets()
    gaps: list[str] = []
    market_mode = request.probability_source == "market"
    if not market_mode and model is None:
        raise ValueError("probability_source=model exige un modelo ajustado")
    ref_books = list(request.reference_bookmakers)
    if market_mode:
        limitations = [
            f"Probabilidades implícitas en las cuotas sin margen de {', '.join(ref_books)} en el momento de la "
            "consulta (matriz de marcadores ajustada a 1X2 y Más/Menos 2,5). Recogen la información que el "
            "mercado ya tenga (alineaciones, bajas), pero no la añaden: el sistema no aporta una ventaja propia.",
            "En el backtesting (docs/12) la cuota previa de Pinnacle sin margen fue tan precisa como el cierre de "
            "bet365, pero buscar diferencias frente a bet365 no dio rentabilidad: un EV positivo aquí es raro y "
            "puede deberse a cuotas desfasadas.",
            "El intervalo solo refleja la diferencia entre casas de referencia y métodos de des-margenado.",
            "Umbrales de los perfiles de riesgo sin calibrar con backtesting.",
        ]
    else:
        limitations = [
            "Probabilidades de un modelo Dixon-Coles ajustado con resultados históricos: no incorpora "
            "alineaciones, lesiones ni motivación salvo como mayor incertidumbre.",
            "Intervalos por aproximación normal de los parámetros (pseudo-verosimilitud ponderada): orientativos.",
            "Umbrales de los perfiles de riesgo sin calibrar con backtesting.",
        ]
    assumptions = [
        "Independencia entre partidos distintos.",
        "Cota inferior de la combinada = producto de las cotas inferiores de cada unidad (conservadora).",
        f"Cuota por selección: {PREFERRED_BOOKMAKER} si se ha introducido; si no, la más alta disponible "
        "(se indica la casa).",
    ]

    # ------------------------------------------------------------------ partidos
    start, end = date_window(request, now)
    tz = ZoneInfo(request.date_range.timezone)
    comps = set(request.competitions)
    in_window: list[Fixture] = []
    for f in fixtures:
        if f.data_origin != request.data_origin:
            raise ValueError(f"{f.event_id}: data_origin {f.data_origin} ≠ {request.data_origin} de la petición")
        if comps and f.competition not in comps:
            continue
        if not start <= f.kickoff.astimezone(tz).date() <= end:
            continue
        if f.kickoff <= now:
            gaps.append(f"{f.event_id}: ya ha empezado; excluido")
            continue
        in_window.append(f)

    matrices: dict[str, tuple[np.ndarray, list[np.ndarray]]] = {}
    market_info: dict[str, dict[str, Any]] = {}
    for k, f in enumerate(in_window):
        if market_mode:
            mm = market_matrices(f.event_id, quotes, ref_books)
            if mm is None:
                gaps.append(f"{f.event_id}: sin 1X2 completo de {', '.join(ref_books)}; partido excluido")
                continue
            matrices[f.event_id] = (mm[0], mm[1])
            market_info[f.event_id] = mm[2]
            if mm[2]["fit_error"] > 0.01:
                gaps.append(f"{f.event_id}: la matriz no reproduce bien el mercado (error {mm[2]['fit_error']:.3f})")
            continue
        assert model is not None
        try:
            matrices[f.event_id] = (
                model.predict_matrix(f.home, f.away),
                model.sample_matrices(f.home, f.away, n_samples, seed + k),
            )
        except KeyError as exc:
            gaps.append(f"{f.event_id}: {exc.args[0]}; partido excluido")
    fx = {f.event_id: f for f in in_window if f.event_id in matrices}

    # ------------------------------------------------------------------ cuotas → selecciones
    allowed = request.allowed_markets()
    usable: list[OddsQuote] = []
    for q in quotes:
        if q.event_id not in fx:
            continue
        if q.data_origin != request.data_origin:
            raise ValueError(f"Cuota de {q.event_id} con data_origin {q.data_origin} en un análisis {request.data_origin}")
        if q.market not in allowed:
            continue
        if q.market not in markets_cfg:
            gaps.append(f"{q.event_id}: mercado {q.market} sin modelo validado; ignorado")
            continue
        if market_mode and q.bookmaker in ref_books:
            continue  # la casa de referencia da la probabilidad, no la cuota de apuesta
        usable.append(q)
    fair = _fair_probs(usable)
    singles = _pick_quotes(usable)

    legs: dict[str, LegEval] = {}
    for n, q in enumerate(sorted(singles, key=lambda q: (q.event_id, q.market, q.line or 0, q.pick)), start=1):
        f = fx[q.event_id]
        central, samples = matrices[q.event_id]
        leg = Leg(q.market, q.pick, q.line)
        p = effective_prob(central, leg, q.odds)
        ps = np.array([effective_prob(m, leg, q.odds) for m in samples])
        ctx = context.get(q.event_id)
        widen = min(MAX_GAP_WIDENING, GAP_WIDENING * len(ctx.critical_gaps)) if ctx else 0.0
        lo = max(0.0, min(p, float(np.quantile(ps, 0.05))) - widen)
        hi = min(1.0, max(p, float(np.quantile(ps, 0.95))) + widen)
        age = odds.odds_age_minutes(q.retrieved_at.isoformat(), now)
        edge_low = lo * q.odds - 1
        reasons = risk.leg_rejections(profile, p, lo, hi, edge_low, age)
        risks_ = []
        if ctx and ctx.critical_gaps:
            risks_.append("Información crítica no verificada: " + "; ".join(ctx.critical_gaps))
        if not leg.is_binary:
            risks_.append("Línea con devolución o medio resultado: probabilidad efectiva = retorno esperado / cuota")
        fp = fair.get((q.event_id, q.market, q.line, q.pick, q.bookmaker))
        if fp is not None and abs(p - fp) > 0.08:
            risks_.append(f"El modelo difiere {abs(p - fp):.0%} de la implícita sin margen: revisar datos o modelo")
        risks_ += [f"No apta para el perfil: {r}" for r in reasons]
        sid = f"S{n}"
        sel = Selection(
            selection_id=sid, event_id=q.event_id, sport="football", competition=f.competition,
            match=MatchTeams(home=f.home, away=f.away), kickoff=f.kickoff, market=q.market, line=q.line,
            pick=q.pick, odds=q.odds,
            odds_source=f"{q.bookmaker} ({'introducida manualmente' if q.bookmaker == PREFERRED_BOOKMAKER else 'fuente indicada por el usuario'})"
            if request.data_origin == "real" else f"{q.bookmaker} (DATO SINTÉTICO)",
            odds_retrieved_at=q.retrieved_at, odds_age_minutes=_r(age),
            implied_prob=_r(odds.implied_prob(q.odds)), fair_implied_prob=None if fp is None else _r(fp),
            devig_method=None if fp is None else "multiplicative",
            model_prob=_r(p), model_prob_low=_r(lo), model_prob_high=_r(hi),
            model_name=(f"mercado({'+'.join(market_info[q.event_id]['books'])})" if market_mode
                        else f"dixon_coles@{model.meta.get('as_of', '?') if model else '?'}"),
            edge=_r(_r(p) * q.odds - 1), edge_low=_r(_r(lo) * q.odds - 1),
            justification=(f"{'Mercado' if market_mode else 'Modelo'}: {p:.1%} [{lo:.1%}–{hi:.1%}] frente a implícita {1 / q.odds:.1%}"
                           + (f" ({fp:.1%} sin margen)" if fp is not None else "") + f"; EV {p * q.odds - 1:+.1%}."),
            risks=risks_, context_refs=ctx.fact_ids if ctx else [], data_origin=request.data_origin,
        )
        legs[sid] = LegEval(sel, q, leg, ps, reasons)

    # ------------------------------------------------------------------ unidades
    units: list[engine.Unit] = []
    for sid, le in legs.items():
        if not le.eligible_reasons:
            s = le.selection
            units.append(engine.Unit(sid, s.event_id, (sid,), s.odds, s.model_prob, s.model_prob_low, s.model_prob_high))
    per_match = min(profile.max_legs_per_match, request.n_selections) if request.allow_same_match else 1
    if request.allow_same_match:
        units += _bet_builder_units(usable, legs, matrices, context, profile, gaps)
    elif any(q.bet_builder_group for q in usable):
        gaps.append("Hay precios 'Crear apuesta' pero allow_same_match=false: ignorados")

    nm = request.n_matches
    min_m = nm.min if nm and nm.min else 1
    max_m = nm.max if nm and nm.max else request.n_selections
    cons = engine.Constraints(request.n_selections, min_m, max_m, request.odds.min, request.odds.max,
                              request.odds.target, per_match)

    empty_reason: str | None = None
    ranked: list[engine.Evaluated] = []
    result = engine.SearchResult([], 0, False, 0)
    if request.n_selections > profile.max_legs:
        empty_reason = (f"El perfil {profile.name} admite como máximo {profile.max_legs} selecciones y se "
                        f"pidieron {request.n_selections}.")
    else:
        result = engine.search(units, cons, profile)
        ranked = engine.rank(result.evaluated, request.odds.target)
        if result.truncated:
            limitations.append(f"Búsqueda acotada a las {engine.MAX_POOL} unidades más robustas o "
                               f"{engine.MAX_EVALUATED} combinaciones.")
    passing = [e for e in ranked if e.passes][: request.max_candidates]

    validation = ({"status": "market"} if market_mode
                  else validation_for_model(model.meta if model else {}, model_validation_status()))
    gated = not market_mode and request.data_origin == "real" and validation.get("status") != "beats_market"
    if gated:
        limitations.insert(0, f"Modelo no validado frente al mercado (estado: {validation.get('status')}). "
                              f"{validation.get('verdict', '')}")
        if not request.exploratory and passing:
            empty_reason = (f"{len(passing)} combinadas superarían el perfil, pero no se presentan: en el backtesting el "
                            f"modelo no supera al mercado (estado: {validation.get('status')}), así que su 'valor' es "
                            "probablemente error del modelo. Usa exploratory=true para verlas marcadas como EXPLORATORIO.")
            passing = []

    if empty_reason is None and not passing:
        empty_reason = _explain_empty(request, legs, units, result, ranked, profile)

    combos = [_to_combination(k, e, legs, request, profile, context) for k, e in enumerate(passing, start=1)]
    if gated and combos:
        for c in combos:
            c.risk_factors.insert(0, "EXPLORATORIO: el modelo no supera al mercado en el backtesting; "
                                     "el EV mostrado no es fiable.")
    comparison = _comparison(passing, ranked, request) if passing else None

    if market_mode:
        sources = [Source(name=f"Probabilidad de mercado {ev}: {', '.join(i['books'])} "
                               f"(λ {i['lambda']:.2f}, μ {i['mu']:.2f}; cuotas desde {i['oldest'].isoformat()})",
                          retrieved_at=i["newest"]) for ev, i in sorted(market_info.items())]
    else:
        assert model is not None
        sources = [Source(name=f"Modelo Dixon-Coles ({', '.join(model.meta.get('sources', [])) or 'sin fuentes registradas'})",
                          retrieved_at=datetime.fromisoformat(model.meta.get("fitted_at", now.isoformat())))]
    books: dict[str, list[datetime]] = defaultdict(list)
    for q in usable:
        books[q.bookmaker].append(q.retrieved_at)
    sources += [Source(name=f"Cuotas {b} ({len(ts)} cuotas; más antigua {min(ts).isoformat()})",
                       retrieved_at=max(ts)) for b, ts in sorted(books.items())]
    for ctx in context.values():
        sources += [Source(name=s["name"], url=s["url"], retrieved_at=datetime.fromisoformat(s["retrieved_at"]))
                    for s in ctx.sources]
    if not context:
        gaps.append("Sin contexto del researcher (lesiones, alineaciones): no se ha ampliado la incertidumbre")

    report = AnalysisReport(
        report_id=report_id or f"{request.data_origin}-{now.strftime('%Y%m%dT%H%M%S')}",
        created_at=now, data_origin=request.data_origin, request=request,
        summary=Summary(date=f"{start.isoformat()}" + (f" a {end.isoformat()}" if end != start else ""),
                        sport=request.sport, competitions=sorted({f.competition for f in fx.values()}),
                        matches_analyzed=len(fx), selections_evaluated=len(legs),
                        target_odds=request.odds.target, risk_profile=profile.name),
        selections=[le.selection for le in legs.values()], candidates=combos, comparison=comparison,
        empty_reason=empty_reason,
        validation=Validation(sources=sources, data_gaps=gaps, assumptions=assumptions, limitations=limitations),
        qa=QAResult(status="approved", checks=[]),
        provenance=Provenance(code_version=_code_version(),
                              model_versions=({"market_implied": "+".join(ref_books)} if market_mode
                                              else {"dixon_coles": str(model.meta.get("fitted_at", "?")) if model else "?"}),
                              random_seed=seed),
        disclaimer=DISCLAIMER_SYNTHETIC if request.data_origin == "synthetic" else DISCLAIMER_REAL,
        match_context=[MatchContextReport(event_id=ev, facts=[ContextFact.model_validate(f) for f in ctx.facts],
                                          critical_gaps=ctx.critical_gaps)
                       for ev, ctx in sorted(context.items()) if ev in fx],
    )
    cfg = risk.load_config()["profiles"]
    audit = qa.audit(report.to_json_dict(), cfg, now)
    return report.model_copy(update={"qa": QAResult.model_validate(audit)})


def _bet_builder_units(usable: list[OddsQuote], legs: dict[str, LegEval],
                       matrices: dict[str, tuple[np.ndarray, list[np.ndarray]]],
                       context: dict[str, MatchContext], profile: risk.RiskProfile,
                       gaps: list[str]) -> list[engine.Unit]:
    """Grupos 'Crear apuesta': probabilidad conjunta desde la matriz, precio de la casa."""
    by_key = {(le.quote.event_id, le.quote.market, le.quote.line, le.quote.pick): sid for sid, le in legs.items()}
    groups: dict[tuple[str, str], list[OddsQuote]] = defaultdict(list)
    for q in usable:
        if q.bet_builder_group:
            groups[(q.event_id, q.bet_builder_group)].append(q)
    out = []
    for (ev, gid), qs in sorted(groups.items()):
        prices = {q.bet_builder_odds for q in qs}
        if len(prices) != 1 or len(qs) < 2:
            gaps.append(f"{ev}/{gid}: grupo 'Crear apuesta' incoherente (precio único y ≥ 2 selecciones); ignorado")
            continue
        sids = [by_key.get((q.event_id, q.market, q.line, q.pick)) for q in qs]
        if None in sids:
            gaps.append(f"{ev}/{gid}: selección del grupo sin evaluar; ignorado")
            continue
        group_legs = [legs[s].leg for s in sids]  # type: ignore[index]
        if not all(lg.is_binary for lg in group_legs):
            gaps.append(f"{ev}/{gid}: mercados con devolución no admitidos en 'Crear apuesta'; ignorado")
            continue
        central, samples = matrices[ev]
        p = joint_effective_prob(central, group_legs)
        if p <= 1e-12:
            gaps.append(f"{ev}/{gid}: selecciones contradictorias; ignorado")
            continue
        ps = np.array([joint_effective_prob(m, group_legs) for m in samples])
        ctx = context.get(ev)
        widen = min(MAX_GAP_WIDENING, GAP_WIDENING * len(ctx.critical_gaps)) if ctx else 0.0
        lo = max(0.0, min(p, float(np.quantile(ps, 0.05))) - widen)
        hi = min(1.0, max(p, float(np.quantile(ps, 0.95))) + widen)
        if any(legs[s].selection.model_prob < profile.min_leg_model_prob for s in sids):  # type: ignore[index]
            continue
        price = prices.pop()
        assert price is not None
        out.append(engine.Unit(f"{ev}:{gid}", ev, tuple(sorted(sids)), price, _r(p), _r(lo), _r(hi), True))  # type: ignore[arg-type]
    return out


def _to_combination(k: int, e: engine.Evaluated, legs: dict[str, LegEval], req: AnalysisRequest,
                    profile: risk.RiskProfile, context: dict[str, MatchContext]) -> Combination:
    builders = [u for u in e.units if u.is_bet_builder]
    singles = [u for u in e.units if not u.is_bet_builder]
    odds_method = ("product_independent_matches" if not builders else
                   "bookmaker_same_match_price" if not singles else "mixed")
    prob_method = "product_independent" if not builders else "score_matrix_joint" if not singles else "mixed"
    sids = [s for u in e.units for s in u.selection_ids]
    notes = ["Partidos distintos: independencia asumida."]
    for u in builders:
        prod = float(np.prod([legs[s].selection.model_prob for s in u.selection_ids]))
        notes.append(f"{u.event_id}: conjunta por matriz de marcadores {u.prob:.1%} (producto ingenuo {prod:.1%}); "
                     f"precio 'Crear apuesta' {u.odds:.2f} (producto de cuotas "
                     f"{float(np.prod([legs[s].selection.odds for s in u.selection_ids])):.2f}).")
    widths = [legs[s].selection.model_prob_high - legs[s].selection.model_prob_low for s in sids]
    factors = []
    if e.ev_minus_2pts < 0:
        factors.append(f"Un error de 2 puntos por selección deja el EV en {e.ev_minus_2pts:+.1%}.")
    factors.append(f"El EV desaparece si las probabilidades están sobrestimadas un {e.breakeven_shrink:.1%} relativo.")
    for s in sids:
        sel = legs[s].selection
        ctx = context.get(sel.event_id)
        if ctx and ctx.critical_gaps:
            factors.append(f"{sel.match.home}–{sel.match.away}: información crítica sin verificar.")
        if sel.odds_age_minutes and sel.odds_age_minutes > 0.5 * profile.max_odds_age_minutes:
            factors.append(f"{s}: cuota con {sel.odds_age_minutes:.0f} min; revisar antes de usarla.")
    budget = req.budget
    stake = risk.suggested_stake(profile, budget.bankroll if budget else None,
                                 budget.max_stake_per_bet if budget else None)
    return Combination(
        combination_id=f"C{k}", selection_ids=sids, n_matches=len(e.units), total_odds=_r(e.total_odds),
        total_odds_method=odds_method, joint_prob=_r(e.joint_prob), joint_prob_low=_r(e.joint_prob_low),
        joint_prob_method=prob_method, fail_prob=_r(1 - _r(e.joint_prob)),
        expected_value=_r(_r(e.joint_prob) * _r(e.total_odds) - 1),
        expected_value_low=_r(_r(e.joint_prob_low) * _r(e.total_odds) - 1),
        sensitivity=Sensitivity(ev_if_probs_minus_2pts=_r(e.ev_minus_2pts), breakeven_prob_shrink=_r(e.breakeven_shrink)),
        uncertainty_level=risk.uncertainty_level(widths),  # type: ignore[arg-type]
        correlation_notes=notes, risk_factors=list(dict.fromkeys(factors)),
        rationale=(f"Cumple el perfil {profile.name}: probabilidad conjunta {e.joint_prob:.1%} "
                   f"(cota inferior {e.joint_prob_low:.1%}), EV bajo el modelo {e.expected_value:+.1%} "
                   f"(pesimista {e.expected_value_low:+.1%}), cuota {e.total_odds:.2f}."),
        suggested_stake=stake, passes_profile=True, rejection_reasons=[],
    )


def _comparison(passing: list[engine.Evaluated], ranked: list[engine.Evaluated], req: AnalysisRequest) -> str:
    lines = []
    for k, e in enumerate(passing, start=1):
        lines.append(f"C{k}: cuota {e.total_odds:.2f}, prob. {e.joint_prob:.1%}, EV {e.expected_value:+.1%} "
                     f"(pesimista {e.expected_value_low:+.1%}), margen de error tolerable {e.breakeven_shrink:.1%}"
                     + (f", distancia a la cuota objetivo {e.target_distance(req.odds.target):.2f} (log)" if req.odds.target else "")
                     + ".")
    rejected = [e for e in ranked if not e.passes]
    lines.append(f"Orden: EV pesimista, después EV central y cercanía a la cuota objetivo. "
                 f"{len(rejected)} combinaciones evaluadas no superaron el perfil.")
    return " ".join(lines)


def _explain_empty(req: AnalysisRequest, legs: dict[str, LegEval], units: list[engine.Unit],
                   result: engine.SearchResult, ranked: list[engine.Evaluated], profile: risk.RiskProfile) -> str:
    if not legs:
        return "No hay selecciones evaluables: faltan partidos en la fecha pedida, cuotas o equipos en el modelo."
    if not units:
        reasons = Counter(r.split(" ")[0] for le in legs.values() for r in le.eligible_reasons)
        return (f"Ninguna de las {len(legs)} selecciones cumple los mínimos del perfil {profile.name} "
                f"(motivos más frecuentes: {', '.join(f'{k} ×{v}' for k, v in reasons.most_common(3))}).")
    if result.n_evaluated == 0:
        return (f"Con {len(units)} selecciones válidas no existe ninguna combinación de {req.n_selections} con cuota "
                f"entre {req.odds.min} y {req.odds.max}, partidos permitidos y probabilidad conjunta ≥ "
                f"{profile.min_joint_prob:.0%}.")
    best = ranked[0]
    reasons = Counter(r.split(" ")[0] + " " + r.split(" ")[1] for e in ranked for r in e.rejection_reasons)
    return (f"Se evaluaron {result.n_evaluated} combinaciones y ninguna supera el perfil {profile.name}. "
            f"La mejor tiene EV {best.expected_value:+.1%} (pesimista {best.expected_value_low:+.1%}) con cuota "
            f"{best.total_odds:.2f}. Motivos más frecuentes: "
            f"{', '.join(f'{k} ×{v}' for k, v in reasons.most_common(3))}. "
            "Concluir que no hay apuesta es un resultado válido.")
