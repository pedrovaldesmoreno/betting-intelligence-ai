"""Instantánea de cuotas actuales desde The Odds API (v4), con clave gratuita del usuario.

- Clave en la variable de entorno ``THE_ODDS_API_KEY`` (fichero ``.env``, nunca en el repositorio).
- Coste: 1 crédito por región y mercado (``h2h,totals`` en ``eu`` = 2 créditos por liga).
- bet365 no está disponible en el plan gratuito: su cuota se añade a mano al ``odds.csv``.
- Las claves de liga cambian poco, pero conviene confirmarlas con ``GET /v4/sports``.

Escribe ``fixtures.csv`` y ``odds.csv`` con el formato de ``betintel.data.inputs`` y
``data_origin = real``. La hora de cada cuota es el ``last_update`` del mercado.
"""

from __future__ import annotations

import csv
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from betintel.data.inputs import FIXTURE_COLUMNS, ODDS_COLUMNS

BASE_URL = "https://api.the-odds-api.com/v4/sports"
SPORT_KEYS = {
    "laliga": "soccer_spain_la_liga",
    "premier": "soccer_epl",
    "bundesliga": "soccer_germany_bundesliga",
    "serie_a": "soccer_italy_serie_a",
    "ligue_1": "soccer_france_ligue_one",
}


def _iso(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).isoformat()


def parse(events: list[dict[str, Any]], competition: str) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Respuesta de ``/odds`` → (filas de fixtures, filas de odds)."""
    fixtures, quotes = [], []
    for ev in events:
        eid, home, away = str(ev["id"]), str(ev["home_team"]), str(ev["away_team"])
        fixtures.append({"event_id": eid, "competition": competition, "home": home, "away": away,
                         "kickoff": _iso(ev["commence_time"]), "data_origin": "real"})
        for bk in ev.get("bookmakers", []):
            for mk in bk.get("markets", []):
                ts = _iso(mk.get("last_update") or bk.get("last_update"))
                base = {"event_id": eid, "bookmaker": str(bk["key"]), "retrieved_at": ts, "data_origin": "real"}
                if mk["key"] == "h2h":
                    names = {home: "home", away: "away", "Draw": "draw"}
                    for o in mk["outcomes"]:
                        if o["name"] in names:
                            quotes.append(base | {"market": "match_result", "line": "", "pick": names[o["name"]],
                                                  "odds": str(o["price"])})
                elif mk["key"] == "totals":
                    for o in mk["outcomes"]:
                        pick = {"Over": "over", "Under": "under"}.get(o["name"])
                        point = o.get("point")
                        if pick and point is not None and round(float(point) * 4) == float(point) * 4:
                            quotes.append(base | {"market": "total_goals", "line": str(float(point)), "pick": pick,
                                                  "odds": str(o["price"])})
    return fixtures, quotes


def fetch(sport_key: str, api_key: str, regions: str = "eu", markets: str = "h2h,totals",
          bookmakers: str | None = None, timeout: float = 30.0) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Llamada a la API. Devuelve (eventos, cabeceras de cuota restante)."""
    params = {"apiKey": api_key, "markets": markets, "oddsFormat": "decimal", "dateFormat": "iso"}
    params |= {"bookmakers": bookmakers} if bookmakers else {"regions": regions}
    url = f"{BASE_URL}/{urllib.parse.quote(sport_key)}/odds?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 (URL fija https)
        data = json.loads(resp.read().decode("utf-8"))
        quota = {k: resp.headers.get(k, "") for k in ("x-requests-remaining", "x-requests-used", "x-requests-last")}
    if not isinstance(data, list):
        raise ValueError(f"Respuesta inesperada de la API: {str(data)[:200]}")
    return data, quota


def api_key_from_env(env_file: str | Path = ".env") -> str:
    key = os.environ.get("THE_ODDS_API_KEY")
    p = Path(env_file)
    if not key and p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("THE_ODDS_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        raise SystemExit("Falta THE_ODDS_API_KEY (en el entorno o en .env). Es gratuita en the-odds-api.com.")
    return key


def write_csv(rows: list[dict[str, str]], columns: list[str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def merge_fixture_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for r in rows:
        seen.setdefault(r["event_id"], r)
    return list(seen.values())


__all__ = ["SPORT_KEYS", "parse", "fetch", "api_key_from_env", "write_csv", "merge_fixture_rows",
           "FIXTURE_COLUMNS", "ODDS_COLUMNS"]
