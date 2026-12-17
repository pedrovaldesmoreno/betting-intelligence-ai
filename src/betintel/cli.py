"""Línea de comandos: ``python -m betintel <comando>``.

Comandos:
  download  Descarga CSV históricos de football-data.co.uk
  fit       Ajusta Dixon-Coles con CSV históricos
  analyze   Ejecuta un análisis de combinadas → informe JSON (+ Markdown)
  validate  Audita un informe JSON (esquema + comprobaciones automáticas)
  backtest  Validación walk-forward frente a las cuotas del mercado
  devig     Implícitas sin margen de un mercado
  demo      Demostración completa con DATOS SINTÉTICOS
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from betintel import odds, qa, risk


def _now(value: str | None) -> datetime:
    if value is None:
        return datetime.now(ZoneInfo("UTC"))
    ts = datetime.fromisoformat(value)
    if ts.tzinfo is None:
        raise SystemExit("--now debe incluir zona horaria, p. ej. 2026-12-18T10:00:00+01:00")
    return ts


def cmd_download(a: argparse.Namespace) -> int:
    from betintel.data import football_data

    for season in a.seasons:
        path = football_data.download(a.division, season, a.dest)
        print(f"{path}  sha256={football_data.sha256(path)[:12]}")
    return 0


def cmd_fit(a: argparse.Namespace) -> int:
    from betintel.data import football_data
    from betintel.models.dixon_coles import fit_dixon_coles

    df = football_data.load_many(a.csv)
    as_of = date.fromisoformat(a.as_of) if a.as_of else (df["date"].max() + timedelta(days=1)).date()
    df = df[df["date"].dt.date < as_of]
    model = fit_dixon_coles(
        df["home"].tolist(), df["away"].tolist(), df["hg"].tolist(), df["ag"].tolist(),
        [d.date() for d in df["date"]], as_of=as_of, xi=a.xi, l2=a.l2,
        meta={"sources": [Path(p).name for p in a.csv],
              "sources_sha256": {Path(p).name: football_data.sha256(p) for p in a.csv},
              "fitted_at": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")},
    )
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    model.save(a.out)
    print(f"Modelo guardado en {a.out}: {len(model.teams)} equipos, {model.meta['n_matches']} partidos, "
          f"ventaja local {model.home:.3f}, rho {model.rho:.3f}, datos hasta {as_of - timedelta(days=1)}")
    return 0


def cmd_analyze(a: argparse.Namespace) -> int:
    from betintel import report as rep
    from betintel.data.inputs import read_context, read_fixtures, read_odds
    from betintel.domain import AnalysisRequest
    from betintel.models.dixon_coles import DixonColesModel
    from betintel.pipeline import analyze

    request = AnalysisRequest.model_validate_json(Path(a.request).read_text(encoding="utf-8"))
    if request.probability_source == "model" and not a.model:
        raise SystemExit("--model es obligatorio con probability_source=model")
    model = DixonColesModel.load(a.model) if a.model else None
    result = analyze(request, model, read_fixtures(a.fixtures), read_odds(a.odds),
                     read_context(a.context), now=_now(a.now), n_samples=a.samples, seed=a.seed)
    data = result.to_json_dict()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md = out.with_suffix(".md")
    md.write_text(rep.to_markdown(data), encoding="utf-8")
    print(f"Informe: {out} y {md}. Candidatas: {len(data['candidates'])}. QA: {data['qa']['status']}")
    if not data["candidates"]:
        print(f"Resultado vacío: {data['empty_reason']}")
    return 0 if data["qa"]["status"] != "rejected" else 2


def cmd_validate(a: argparse.Namespace) -> int:
    data = json.loads(Path(a.report).read_text(encoding="utf-8"))
    result = qa.audit(data, risk.load_config()["profiles"], _now(a.now) if a.now else None)
    for c in result["checks"]:
        print(f"{'OK   ' if c['passed'] else 'FALLO'} {c['name']}" + (f" — {c['detail']}" if c.get("detail") else ""))
    print(f"ESTADO: {result['status']}")
    return 0 if result["status"] != "rejected" else 2


def _pct(x: object) -> str:
    return "—" if x is None else f"{x:+.1%}"  # type: ignore[str-format]


def _backtest_md(r: dict[str, Any]) -> str:
    L = ["# Backtesting walk-forward", "", "> Resultados históricos SIMULADOS. No implican rentabilidad futura.", ""]
    t = r.get("tuning")
    if t:
        L += [f"**Elección de parámetros en validación** ({t['validation_period']['first']} → "
              f"{t['validation_period']['last']}, {t['n_validation']} partidos, origen móvil): "
              + ", ".join(f"{k} → {v:.4f}" for k, v in t["validation_log_loss"].items())
              + f". Elegido: **xi={t['chosen_xi']}, l2={t['chosen_l2']}**. El periodo de test no se usó.", ""]
    L += [f"Test {r['period']['first']} → {r['period']['last']} · {r['n_predicted']} partidos · "
          f"{r['n_fits']} reajustes · con prior de ascendido: {r['n_promoted_prior']} · predicciones extremas: "
          f"{r.get('n_extreme_predictions', '—')} · sin fugas: {r['no_leakage']}", "",
          "## 1X2: modelo frente a referencias (cada una en sus propios partidos)", "",
          "| Referencia | n | Log loss ref. | Log loss modelo | Diferencia [IC 95 %] | Brier ref./modelo | RPS ref./modelo |",
          "|---|---|---|---|---|---|---|"]
    for name, v in r["references"].items():
        lo, hi = v["log_loss_diff_ci95"]
        L.append(f"| {name} | {v['n']} | {v['reference']['log_loss']:.4f} | {v['model_same_rows']['log_loss']:.4f} "
                 f"| {v['log_loss_diff']:+.4f} [{lo:+.4f}, {hi:+.4f}] | {v['reference']['brier']:.4f}/{v['model_same_rows']['brier']:.4f} "
                 f"| {v['reference']['rps']:.4f}/{v['model_same_rows']['rps']:.4f} |")
    sr = r.get("same_rows")
    if sr:
        L += ["", f"Mismas filas ({sr['n']}): modelo {sr['model_log_loss']:.4f} · bet365 cierre "
                  f"{sr['bet365_close_log_loss']:.4f} · Pinnacle cierre {sr['pinnacle_close_log_loss']:.4f}."]
    m, b = r["model_all"], r["base_rates"]
    L += ["", f"Todos los partidos: modelo {m['log_loss']:.4f} · frecuencias base {b['log_loss']:.4f} (log loss).", "",
          "## Por temporada", "", "| Temporada | n | Modelo | bet365 cierre (n) | n Pinnacle |", "|---|---|---|---|---|"]
    for s in r["by_season"]:
        ref = f"{s['bet365_close_log_loss']:.4f} ({s['n_bet365_close']})" if "bet365_close_log_loss" in s else "—"
        L.append(f"| {s['season']} | {s['n']} | {s['model_log_loss']:.4f} | {ref} | {s.get('n_pinnacle_close', '—')} |")
    c = r["calibration"]
    if "home" in c:
        L += ["", f"## Calibración (ECE, {c['bins']}, n={c['n']})", "", "| Resultado | Modelo | bet365 cierre |", "|---|---|---|"]
        L += [f"| {o} | {c[o]['model_ece']:.3f} | {c[o]['bet365_close_ece']:.3f} |" for o in ("home", "draw", "away")]
    L += ["", "## Apuestas simuladas (cuota previa de bet365; IC por bootstrap de partidos)", "",
          "| Mercado | Umbral EV | Apuestas | ROI | IC 95 % | CLV (EV vs cierre sin margen) |", "|---|---|---|---|---|---|"]
    sims = [("1X2", s) for s in r["simulations_1x2"]] + [("O/U 2,5", s) for s in r["over_under_25"].get("simulations", [])]
    for mk, s in sims:
        thr = "todas" if s["ev_threshold"] is None else f"{s['ev_threshold']:.0%}"
        ci = "—" if not s.get("roi_ci95") else f"[{s['roi_ci95'][0]:+.1%}, {s['roi_ci95'][1]:+.1%}]"
        L.append(f"| {mk} | {thr} | {s['n_bets']} | {_pct(s['roi'])} | {ci} | {_pct(s.get('clv'))} |")
    L += ["", f"Variantes de apuesta simuladas en test: {r['n_variants_tested']} (umbrales anidados × mercados)"
          + (f"; combinaciones de parámetros validadas solo por log loss: {r['n_param_combinations_validated']}"
             if r.get("n_param_combinations_validated") else "") + ".", "",
          f"**Estado del modelo:** `{r['model_status']}` (por mercado: "
          + ", ".join(f"{k} `{v}`" for k, v in r.get("market_status", {}).items()) + ")", "",
          f"**Veredicto:** {r['verdict']}", ""]
    if "blend" in r:
        w = r["blend"]["weights"]
        L += ["---", "", f"# Mezcla modelo + apertura de bet365 (w 1X2 = {w['w_1x2']:.3f}, "
              f"w O/U = {w['w_over_under_25']:.3f}; elegidos en validación con {w['n_validation']} partidos)", "",
              "w = 1 es solo el modelo; w = 0 es solo la cuota de apertura sin margen.", ""]
        L += _backtest_md({k: v for k, v in r["blend"].items() if k != "tuning"}).split("\n")[4:]
    return "\n".join(L)


def cmd_backtest(a: argparse.Namespace) -> int:
    import pandas as pd

    from betintel import backtest
    from betintel.data import football_data

    df = football_data.load_many(a.csv)
    cfg = backtest.BacktestConfig(xi=a.xi, l2=a.l2, refit_days=a.refit_days, min_train_matches=a.min_train,
                                  ev_thresholds=tuple(a.thresholds))
    until = pd.Timestamp(a.validation_until) if a.validation_until else None
    res = backtest.run(df, cfg, xi_grid=a.xi_grid, validation_until=until, l2_grid=a.l2_grid, blend=a.blend)
    res["sources"] = {Path(p).name: football_data.sha256(p) for p in a.csv}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(_backtest_md(res), encoding="utf-8")
    print(f"Estado del modelo: {res['model_status']}. {res['verdict']}")
    if "blend" in res:
        print(f"Mezcla con apertura: {res['blend']['model_status']}. {res['blend']['verdict']}")
    print(f"Informe: {out} y {out.with_suffix('.md')}")
    if a.save_status:
        t = res.get("tuning") or {}
        status = {"model": "dixon_coles", "status": res["model_status"], "verdict": res["verdict"],
                  "market_status": res["market_status"],
                  "period": res["period"], "xi": res["config"]["xi"], "l2": res["config"]["l2"],
                  "validation": {k: t[k] for k in ("validation_period", "n_validation", "xi_grid", "l2_grid")
                                 if k in t} or None,
                  "main_reference": res["main_reference"],
                  "sources": sorted(res["sources"]), "created_at": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")}
        if "blend" in res:
            b = res["blend"]
            # Solo informativo: la puerta lee únicamente "status" del nivel superior (modelo solo).
            status["blend_evaluation"] = {"model": b["model"], "result": b["model_status"],
                                          "market_result": b["market_status"], "verdict": b["verdict"],
                                          "weights": b["weights"], "used_by_gate": False}
        Path(a.save_status).write_text(json.dumps(status, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Estado de validación guardado en {a.save_status}")
    return 0


def _sharp_md(r: dict[str, Any]) -> str:
    L = ["# Estrategia: Pinnacle previo (sin margen) frente a la cuota previa de bet365", "",
         "> Resultados históricos SIMULADOS. No implican rentabilidad futura.", "",
         f"Validación {r['validation_period']['first']} → {r['validation_period']['last']} (elige umbral y "
         f"des-margenado) · Test {r['test_period']['first']} → {r['test_period']['last']} (evaluado una vez). "
         f"Variantes probadas en validación: {r['n_variants_validated']}.", ""]
    q = r.get("quality_test")
    if q:
        L += [f"Calidad 1X2 en test ({q['n']} partidos, log loss): Pinnacle previo {q['pinnacle_pre_log_loss']:.4f} · "
              f"bet365 previo {q['bet365_pre_log_loss']:.4f} · bet365 cierre {q['bet365_close_log_loss']:.4f}. "
              f"Pinnacle previo − bet365 cierre: {q['pinnacle_pre_minus_bet365_close']:+.4f} "
              f"[{q['ci95'][0]:+.4f}, {q['ci95'][1]:+.4f}].", ""]
    for market, e in r["markets"].items():
        L += [f"## {market}", "", f"**Estado:** `{e['status']}`" + (f" ({e['reason']})" if e.get("reason") else ""), ""]
        if e.get("validation", {}).get("chosen"):
            ch = e["validation"]["chosen"]
            L.append(f"Elegido en validación: umbral {ch['threshold']:.0%}, des-margenado {ch['devig']}.")
            L.append("")
        L += ["| Periodo | Umbral | Método | Apuestas | ROI | IC 95 % | CLV bet365 | CLV Pinnacle |", "|---|---|---|---|---|---|---|---|"]
        rows = [("validación", s) for s in e["validation"]["grid"]] + [("TEST (elegida)", e["test"])] if e.get("test") else \
            [("validación", s) for s in e["validation"]["grid"]]
        rows += [("test (todas)", s) for s in e.get("test_all_variants", [])]
        for per, s in rows:
            ci = "—" if not s.get("roi_ci95") else f"[{s['roi_ci95'][0]:+.1%}, {s['roi_ci95'][1]:+.1%}]"
            L.append(f"| {per} | {s['threshold']:.0%} | {s['devig']} | {s['n_bets']} | {_pct(s['roi'])} | {ci} "
                     f"| {_pct(s.get('clv_bet365'))} | {_pct(s.get('clv_pinnacle'))} |")
        L.append("")
    L += [f"**Estado global:** `{r['status']}`", ""]
    return "\n".join(L)


def cmd_backtest_sharp(a: argparse.Namespace) -> int:
    import pandas as pd

    from betintel import sharp
    from betintel.data import football_data

    df = football_data.load_many(a.csv)
    res = sharp.run(df, pd.Timestamp(a.validation_until), thresholds=tuple(a.thresholds), min_bets=a.min_bets)
    res["sources"] = {Path(p).name: football_data.sha256(p) for p in a.csv}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(_sharp_md(res), encoding="utf-8")
    print(f"Estado: {res['status']} · " + ", ".join(f"{k}: {v['status']}" for k, v in res["markets"].items()))
    print(f"Informe: {out} y {out.with_suffix('.md')}")
    return 0


def cmd_odds_snapshot(a: argparse.Namespace) -> int:
    from betintel.data import odds_api

    key = odds_api.api_key_from_env(a.env)
    leagues = a.league or ["laliga"]
    fixtures, quotes, quota = [], [], {}
    for lg in leagues:
        sport = odds_api.SPORT_KEYS.get(lg, lg)
        events, quota = odds_api.fetch(sport, key, regions=a.regions, markets="h2h,totals", bookmakers=a.bookmakers)
        f, q = odds_api.parse(events, lg)
        fixtures += f
        quotes += q
    out = Path(a.out_dir)
    odds_api.write_csv(odds_api.merge_fixture_rows(fixtures), odds_api.FIXTURE_COLUMNS, out / "fixtures.csv")
    odds_api.write_csv(quotes, odds_api.ODDS_COLUMNS, out / "odds.csv")
    books = sorted({q["bookmaker"] for q in quotes})
    print(f"{len(fixtures)} partidos y {len(quotes)} cuotas de {len(books)} casas ({', '.join(books)}) en {out}")
    print(f"Créditos restantes de la API: {quota.get('x-requests-remaining', '?')} (usados {quota.get('x-requests-used', '?')})")
    print("Añade a mano las cuotas de bet365 (bookmaker=bet365, con su hora) en odds.csv usando los mismos event_id.")
    return 0


def cmd_devig(a: argparse.Namespace) -> int:
    print(json.dumps({"overround": odds.overround(a.odds),
                      "fair_probs": odds.DEVIG_METHODS[a.method](a.odds), "method": a.method}, indent=2))
    return 0


def cmd_demo(a: argparse.Namespace) -> int:
    from betintel import report as rep
    from betintel import synthetic
    from betintel.data.inputs import read_fixtures, read_odds
    from betintel.domain import AnalysisRequest
    from betintel.models.dixon_coles import fit_dixon_coles
    from betintel.pipeline import analyze

    out = Path(a.out)
    params = synthetic.true_params()
    hist = synthetic.simulate_history(params)
    day = (hist["date"].max() + timedelta(days=7)).date()
    model = fit_dixon_coles(hist["home"].tolist(), hist["away"].tolist(), hist["hg"].tolist(), hist["ag"].tolist(),
                            [d.date() for d in hist["date"]], as_of=day, xi=0.0019,
                            meta={"sources": ["simulación sintética"], "fitted_at": f"{day.isoformat()}T09:00:00+01:00"})
    fx, od = synthetic.write_inputs(params, out, day)
    request = AnalysisRequest.model_validate({
        "sport": "football", "date_range": {"preset": "today", "timezone": "Europe/Madrid"},
        "n_selections": a.selections, "odds": {"min": a.min_odds, "max": a.max_odds},
        "risk_profile": a.risk, "markets_allowed": ["match_result", "double_chance", "total_goals", "btts"],
        "max_candidates": 3, "budget": {"bankroll": 500, "max_stake_per_bet": 10}, "data_origin": "synthetic",
    })
    now = datetime.combine(day, datetime.min.time(), synthetic.TZ).replace(hour=10, minute=15)
    result = analyze(request, model, read_fixtures(fx), read_odds(od), now=now, report_id="demo-sintetica")
    data = result.to_json_dict()
    (out / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "report.md").write_text(rep.to_markdown(data), encoding="utf-8")
    print(f"DEMO SINTÉTICA en {out}: {len(data['candidates'])} candidatas, QA {data['qa']['status']}")
    if not data["candidates"]:
        print(f"Resultado vacío: {data['empty_reason']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="betintel", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("download", help="Descargar CSV de football-data.co.uk")
    d.add_argument("--division", required=True, help="p. ej. SP1 (LaLiga), E0 (Premier)")
    d.add_argument("--seasons", nargs="+", required=True, help="p. ej. 2324 2425")
    d.add_argument("--dest", default="data/raw")
    d.set_defaults(func=cmd_download)

    f = sub.add_parser("fit", help="Ajustar Dixon-Coles")
    f.add_argument("--csv", nargs="+", required=True)
    f.add_argument("--as-of", help="Fecha de corte (exclusiva), AAAA-MM-DD")
    f.add_argument("--xi", type=float, default=0.001, help="Decaimiento temporal por día (por defecto, el elegido en validación; ver config/model_validation.json)")
    f.add_argument("--l2", type=float, default=10.0, help="Regularización de ataques y defensas (por defecto, la elegida en validación)")
    f.add_argument("--out", required=True)
    f.set_defaults(func=cmd_fit)

    an = sub.add_parser("analyze", help="Analizar combinadas")
    an.add_argument("--request", required=True)
    an.add_argument("--model", help="Modelo ajustado (no hace falta con probability_source=market)")
    an.add_argument("--fixtures", required=True)
    an.add_argument("--odds", required=True)
    an.add_argument("--context")
    an.add_argument("--now", help="Hora de referencia ISO con zona (por defecto, ahora)")
    an.add_argument("--samples", type=int, default=300)
    an.add_argument("--seed", type=int, default=20261217)
    an.add_argument("--out", required=True)
    an.set_defaults(func=cmd_analyze)

    v = sub.add_parser("validate", help="Auditar un informe")
    v.add_argument("report")
    v.add_argument("--now")
    v.set_defaults(func=cmd_validate)

    bt = sub.add_parser("backtest", help="Validación walk-forward")
    bt.add_argument("--csv", nargs="+", required=True)
    bt.add_argument("--xi", type=float, default=0.0, help="xi fijo (si no se usa --xi-grid)")
    bt.add_argument("--l2", type=float, default=0.0, help="l2 fijo (si no se usa --l2-grid)")
    bt.add_argument("--l2-grid", type=float, nargs="+", help="Valores de l2 a elegir en validación")
    bt.add_argument("--blend", action="store_true",
                    help="Evaluar también la mezcla con la cuota de apertura (peso elegido en validación)")
    bt.add_argument("--xi-grid", type=float, nargs="+", help="Valores de xi a elegir en validación")
    bt.add_argument("--validation-until", help="Fin (exclusivo) del periodo de validación, AAAA-MM-DD")
    bt.add_argument("--save-status", help="Guardar el estado de validación (p. ej. config/model_validation.json)")
    bt.add_argument("--refit-days", type=int, default=7)
    bt.add_argument("--min-train", type=int, default=380, help="Partidos iniciales solo de entrenamiento")
    bt.add_argument("--thresholds", type=float, nargs="+", default=[0.0, 0.03, 0.05, 0.10])
    bt.add_argument("--out", required=True)
    bt.set_defaults(func=cmd_backtest)

    bs = sub.add_parser("backtest-sharp", help="Validar Pinnacle previo frente a la cuota previa de bet365")
    bs.add_argument("--csv", nargs="+", required=True)
    bs.add_argument("--validation-until", required=True, help="Fin (exclusivo) de la validación, AAAA-MM-DD")
    bs.add_argument("--thresholds", type=float, nargs="+", default=[0.0, 0.02, 0.04, 0.06])
    bs.add_argument("--min-bets", type=int, default=100, help="Apuestas mínimas en validación para elegir variante")
    bs.add_argument("--out", required=True)
    bs.set_defaults(func=cmd_backtest_sharp)

    os_ = sub.add_parser("odds-snapshot", help="Cuotas actuales de The Odds API (clave gratuita en .env)")
    os_.add_argument("--league", nargs="+", help="laliga, premier, bundesliga, serie_a, ligue_1 o una clave de la API")
    os_.add_argument("--regions", default="eu", help="Regiones de casas (1 crédito por región y mercado)")
    os_.add_argument("--bookmakers", help="Lista de casas separadas por coma (sustituye a --regions)")
    os_.add_argument("--env", default=".env")
    os_.add_argument("--out-dir", required=True, help="p. ej. data/live/2026-12-19")
    os_.set_defaults(func=cmd_odds_snapshot)

    dv = sub.add_parser("devig", help="Quitar el margen a un mercado")
    dv.add_argument("--odds", type=float, nargs="+", required=True)
    dv.add_argument("--method", choices=sorted(odds.DEVIG_METHODS), default="multiplicative")
    dv.set_defaults(func=cmd_devig)

    dm = sub.add_parser("demo", help="Demostración con datos sintéticos")
    dm.add_argument("--out", default="reports/demo")
    dm.add_argument("--selections", type=int, default=2)
    dm.add_argument("--min-odds", type=float, default=2.0)
    dm.add_argument("--max-odds", type=float, default=6.0)
    dm.add_argument("--risk", default="moderate", choices=["conservative", "moderate", "high"])
    dm.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, KeyError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
