"""Comandos de la CLI."""

from __future__ import annotations

import json

from betintel.cli import main


def test_demo_and_validate(tmp_path, capsys) -> None:
    assert main(["demo", "--out", str(tmp_path), "--risk", "high"]) == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["data_origin"] == "synthetic"
    assert (tmp_path / "report.md").read_text(encoding="utf-8").startswith("**DATOS SINTÉTICOS")
    assert main(["validate", str(tmp_path / "report.json")]) == 0
    assert "ESTADO" in capsys.readouterr().out


def test_fit_and_analyze_roundtrip(tmp_path, synthetic_world) -> None:
    hist = synthetic_world["hist"]
    csv_path = tmp_path / "SYN_hist.csv"
    out = hist.assign(Date=hist["date"].dt.strftime("%d/%m/%Y"), Div="SYN", HomeTeam=hist["home"],
                      AwayTeam=hist["away"], FTHG=hist["hg"], FTAG=hist["ag"])
    out[["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]].to_csv(csv_path, index=False)
    model_path = tmp_path / "model.json"
    assert main(["fit", "--csv", str(csv_path), "--out", str(model_path)]) == 0
    req = {"sport": "football", "date_range": {"preset": "today"}, "n_selections": 2,
           "odds": {"min": 1.5, "max": 8}, "risk_profile": "high",
           "markets_allowed": ["match_result", "total_goals", "btts", "double_chance"], "data_origin": "synthetic"}
    (tmp_path / "req.json").write_text(json.dumps(req), encoding="utf-8")
    rc = main(["analyze", "--request", str(tmp_path / "req.json"), "--model", str(model_path),
               "--fixtures", str(synthetic_world["fixtures"]), "--odds", str(synthetic_world["odds"]),
               "--now", synthetic_world["now"].isoformat(), "--samples", "60", "--out", str(tmp_path / "r.json")])
    assert rc == 0
    assert (tmp_path / "r.md").exists()


def test_devig_and_errors(capsys) -> None:
    assert main(["devig", "--odds", "2.1", "3.4", "3.6", "--method", "shin"]) == 0
    assert "fair_probs" in capsys.readouterr().out
    assert main(["devig", "--odds", "0.9", "2"]) == 1
