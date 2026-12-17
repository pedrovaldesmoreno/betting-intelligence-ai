"""Conversión de la respuesta de The Odds API (sin red)."""

from __future__ import annotations

from betintel.data import odds_api
from betintel.data.inputs import read_fixtures, read_odds

SAMPLE = [{
    "id": "abc123", "sport_key": "soccer_spain_la_liga", "commence_time": "2026-12-20T20:00:00Z",
    "home_team": "Real Betis", "away_team": "Sevilla",
    "bookmakers": [{
        "key": "pinnacle", "title": "Pinnacle", "last_update": "2026-12-18T10:00:00Z",
        "markets": [
            {"key": "h2h", "last_update": "2026-12-18T10:01:00Z", "outcomes": [
                {"name": "Real Betis", "price": 2.10}, {"name": "Sevilla", "price": 3.60}, {"name": "Draw", "price": 3.40}]},
            {"key": "totals", "last_update": "2026-12-18T10:02:00Z", "outcomes": [
                {"name": "Over", "price": 2.05, "point": 2.5}, {"name": "Under", "price": 1.82, "point": 2.5},
                {"name": "Over", "price": 1.9, "point": 2.3}]},
        ]}],
}]


def test_parse_and_roundtrip(tmp_path) -> None:
    fx, od = odds_api.parse(SAMPLE, "LaLiga")
    assert fx == [{"event_id": "abc123", "competition": "LaLiga", "home": "Real Betis", "away": "Sevilla",
                   "kickoff": "2026-12-20T20:00:00+00:00", "data_origin": "real"}]
    picks = {(q["market"], q["line"], q["pick"]): q["odds"] for q in od}
    assert picks == {("match_result", "", "home"): "2.1", ("match_result", "", "away"): "3.6",
                     ("match_result", "", "draw"): "3.4", ("total_goals", "2.5", "over"): "2.05",
                     ("total_goals", "2.5", "under"): "1.82"}   # la línea 2,3 no es válida y se descarta
    assert all(q["bookmaker"] == "pinnacle" for q in od)
    assert {q["retrieved_at"] for q in od if q["market"] == "match_result"} == {"2026-12-18T10:01:00+00:00"}
    odds_api.write_csv(fx, odds_api.FIXTURE_COLUMNS, tmp_path / "f.csv")
    odds_api.write_csv(od, odds_api.ODDS_COLUMNS, tmp_path / "o.csv")
    assert read_fixtures(tmp_path / "f.csv")[0].home == "Real Betis"
    assert len(read_odds(tmp_path / "o.csv")) == 5


def test_api_key_from_env_file(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("THE_ODDS_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nTHE_ODDS_API_KEY='k123'\n", encoding="utf-8")
    assert odds_api.api_key_from_env(env) == "k123"
    monkeypatch.setenv("THE_ODDS_API_KEY", "fromenv")
    assert odds_api.api_key_from_env(env) == "fromenv"


def test_cli_odds_snapshot_without_network(tmp_path, monkeypatch) -> None:
    from betintel.cli import main

    monkeypatch.setenv("THE_ODDS_API_KEY", "k")
    calls = []

    def fake_fetch(sport, key, regions="eu", markets="h2h,totals", bookmakers=None, timeout=30.0):
        calls.append((sport, key, regions, markets))
        return SAMPLE, {"x-requests-remaining": "498", "x-requests-used": "2"}

    monkeypatch.setattr(odds_api, "fetch", fake_fetch)
    assert main(["odds-snapshot", "--league", "laliga", "--out-dir", str(tmp_path)]) == 0
    assert calls == [("soccer_spain_la_liga", "k", "eu", "h2h,totals")]
    assert len(read_odds(tmp_path / "odds.csv")) == 5 and read_fixtures(tmp_path / "fixtures.csv")[0].competition == "laliga"
