"""Lectura de calendario, cuotas manuales, contexto y CSV de football-data.co.uk."""

from __future__ import annotations

import json

import pytest

from betintel.data import football_data
from betintel.data.inputs import read_context, read_fixtures, read_odds

HEADER = "event_id,market,line,pick,odds,bookmaker,retrieved_at,bet_builder_group,bet_builder_odds,data_origin\n"


def _write(tmp_path, name: str, text: str):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_read_odds_ok(tmp_path) -> None:
    p = _write(tmp_path, "o.csv", HEADER + "E1,total_goals,2.5,over,1.95,bet365,2026-12-18T10:00:00+01:00,,,real\n")
    (q,) = read_odds(p)
    assert q.line == 2.5 and q.odds == 1.95 and q.retrieved_at.utcoffset() is not None


@pytest.mark.parametrize(
    ("row", "msg"),
    [
        ("E1,match_result,,home,1.0,bet365,2026-12-18T10:00:00+01:00,,,real", "cuota"),
        ("E1,match_result,,home,abc,bet365,2026-12-18T10:00:00+01:00,,,real", "numérica"),
        ("E1,match_result,,home,2.0,bet365,2026-12-18T10:00:00,,,real", "zona horaria"),
        ("E1,total_goals,,over,2.0,bet365,2026-12-18T10:00:00+01:00,,,real", "línea"),
        ("E1,corners_total,9.5,over,2.0,bet365,2026-12-18T10:00:00+01:00,,,real", "mercado"),
        ("E1,match_result,,home,2.0,,2026-12-18T10:00:00+01:00,,,real", "bookmaker"),
        ("E1,match_result,,home,2.0,bet365,2026-12-18T10:00:00+01:00,G1,,real", "juntos"),
        ("E1,match_result,,home,2.0,bet365,2026-12-18T10:00:00+01:00,,,inventado", "data_origin"),
    ],
)
def test_read_odds_rejects_bad_rows(tmp_path, row: str, msg: str) -> None:
    with pytest.raises(ValueError, match=msg):
        read_odds(_write(tmp_path, "o.csv", HEADER + row + "\n"))


def test_read_odds_rejects_duplicates(tmp_path) -> None:
    row = "E1,match_result,,home,2.0,bet365,2026-12-18T10:00:00+01:00,,,real\n"
    with pytest.raises(ValueError, match="duplicada"):
        read_odds(_write(tmp_path, "o.csv", HEADER + row + row))


def test_read_fixtures(tmp_path) -> None:
    text = ("event_id,competition,home,away,kickoff,data_origin\n"
            "E1,LaLiga,Real Madrid,Atlético,2026-12-18T21:00:00+01:00,real\n")
    (f,) = read_fixtures(_write(tmp_path, "f.csv", text))
    assert f.home == "Real Madrid"
    with pytest.raises(ValueError, match="duplicado"):
        read_fixtures(_write(tmp_path, "f2.csv", text + text.splitlines()[1] + "\n"))


def test_read_context_requires_sources(tmp_path) -> None:
    good = [{"event_id": "E1", "critical_gaps": ["portero"], "facts": [
        {"fact_id": "f1", "category": "lineup", "team": "home", "statement": "Once confirmado por el club",
         "status": "confirmed", "source": {"name": "Club", "url": "https://example.org"},
         "retrieved_at": "2026-12-18T09:00:00+01:00"}]}]
    ctx = read_context(_write(tmp_path, "c.json", json.dumps(good)))
    assert ctx["E1"].critical_gaps == ["portero"] and ctx["E1"].fact_ids == ["f1"]
    assert ctx["E1"].facts[0]["category"] == "lineup" and ctx["E1"].facts[0]["status"] == "confirmed"
    nostatement = [{"event_id": "E1", "facts": [{"fact_id": "f1", "source": {"name": "x", "url": "https://x.org"},
                                                 "retrieved_at": "2026-12-18T09:00:00+01:00"}]}]
    with pytest.raises(ValueError, match="enunciado"):
        read_context(_write(tmp_path, "c3.json", json.dumps(nostatement)))
    bad = [{"event_id": "E1", "facts": [{"fact_id": "f1", "source": {"name": "x"}}]}]
    with pytest.raises(ValueError, match="sin fuente"):
        read_context(_write(tmp_path, "c2.json", json.dumps(bad)))
    assert read_context(None) == {}


def test_football_data_loader_handles_both_date_formats(tmp_path) -> None:
    text = ("Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,B365H,B365D,B365A,HC,AC\n"
            "SP1,15/08/2024,Athletic Club,Getafe,1,1,1.6,3.8,6.0,7,3\n"
            "SP1,16/08/24,Betis,Girona,1,1,2.3,3.4,3.1,5,6\n"
            "SP1,17/08/2024,Celta,Alaves,,,2.0,3.4,3.9,,\n")
    df = football_data.load(_write(tmp_path, "SP1.csv", text))
    assert len(df) == 2  # la fila sin resultado se descarta
    assert df["date"].dt.year.tolist() == [2024, 2024]
    assert df["B365H"].tolist() == [1.6, 2.3] and "HC" in df.columns


def test_football_data_missing_columns(tmp_path) -> None:
    with pytest.raises(ValueError, match="faltan"):
        football_data.load(_write(tmp_path, "x.csv", "Date,HomeTeam\n01/01/2024,A\n"))


def test_season_url() -> None:
    assert football_data.season_url("SP1", "2425") == "https://www.football-data.co.uk/mmz4281/2425/SP1.csv"
    with pytest.raises(ValueError):
        football_data.season_url("SP1", "2024")
