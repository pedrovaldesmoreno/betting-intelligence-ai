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
        [d.date() for d in df["date"]], as_of=as_of, xi=a.xi,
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
    result = analyze(request, DixonColesModel.load(a.model), read_fixtures(a.fixtures), read_odds(a.odds),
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


def _backtest_md(results: list[dict[str, object]]) -> str:
    lines = ["# Backtesting walk-forward", "", "> Resultados históricos SIMULADOS. No implican rentabilidad futura.", ""]
    for r in results:
        cfg, m = r["config"], r["metrics_1x2"]  # type: ignore[index]
        lines += [f"## xi = {cfg['xi']}", "",  # type: ignore[index]
                  f"Periodo {r['period']['first']} → {r['period']['last']} · partidos comparados {r['n_compared']} · "  # type: ignore[index]
                  f"reajustes {r['n_fits']} · sin fugas: {r['no_leakage']}", "",
                  "| Fuente | Etiqueta | Log loss | Brier | RPS |", "|---|---|---|---|---|"]
        for name, v in m.items():  # type: ignore[union-attr]
            lines.append(f"| {name} | {v['label']} | {v['log_loss']:.4f} | {v['brier']:.4f} | {v['rps']:.4f} |")
        lines += ["", f"Calibración (P local): ECE {r['calibration_home']['ece']:.3f}", "",  # type: ignore[index]
                  "| Mercado | Umbral EV | Apuestas | ROI | IC 95 % | CLV |", "|---|---|---|---|---|---|"]
        sims = [("1X2", s) for s in r["simulations_1x2"]] + [("O/U 2,5", s) for s in r["over_under_25"].get("simulations", [])]  # type: ignore[union-attr,operator]
        for mk, s in sims:
            roi = "—" if s["roi"] is None else f"{s['roi']:+.1%}"
            ci = "—" if not s.get("roi_ci95") else f"[{s['roi_ci95'][0]:+.1%}, {s['roi_ci95'][1]:+.1%}]"
            clv = "—" if s.get("clv") is None else f"{s['clv']:+.1%}"
            lines.append(f"| {mk} | {s['ev_threshold']:.0%} | {s['n_bets']} | {roi} | {ci} | {clv} |")
        lines += ["", f"**Veredicto:** {r['verdict']}", ""]
    return "\n".join(lines)


def cmd_backtest(a: argparse.Namespace) -> int:
    from betintel import backtest
    from betintel.data import football_data

    df = football_data.load_many(a.csv)
    results = []
    for xi in a.xi:
        cfg = backtest.BacktestConfig(xi=xi, refit_days=a.refit_days, min_train_matches=a.min_train,
                                      ev_thresholds=tuple(a.thresholds))
        res = backtest.run(df, cfg)
        res["sources"] = {Path(p).name: football_data.sha256(p) for p in a.csv}
        results.append(res)
        m = res["metrics_1x2"]
        print(f"xi={xi}: log loss modelo {m['model_1x2']['log_loss']:.4f} | mejor referencia "
              f"{res['best_reference']} {m[res['best_reference']]['log_loss']:.4f} | sin fugas: {res['no_leakage']}")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(_backtest_md(results), encoding="utf-8")
    print(f"Informe: {out} y {out.with_suffix('.md')}")
    if len(a.xi) > 1:
        print(f"Aviso: se han probado {len(a.xi)} valores de xi; elegir uno con este mismo periodo es sobreajuste.")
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
    f.add_argument("--xi", type=float, default=0.0019, help="Decaimiento temporal por día")
    f.add_argument("--out", required=True)
    f.set_defaults(func=cmd_fit)

    an = sub.add_parser("analyze", help="Analizar combinadas")
    an.add_argument("--request", required=True)
    an.add_argument("--model", required=True)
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
    bt.add_argument("--xi", type=float, nargs="+", default=[0.0019])
    bt.add_argument("--refit-days", type=int, default=7)
    bt.add_argument("--min-train", type=int, default=380, help="Partidos iniciales solo de entrenamiento")
    bt.add_argument("--thresholds", type=float, nargs="+", default=[0.0, 0.03, 0.05, 0.10])
    bt.add_argument("--out", required=True)
    bt.set_defaults(func=cmd_backtest)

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
