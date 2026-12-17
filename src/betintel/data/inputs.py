"""Ficheros de entrada del análisis: calendario, cuotas manuales y contexto.

Formatos documentados en ``.claude/skills/odds-and-value/references/manual-odds-format.md``
y en ``docs/08-uso-fase-2.md``.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from betintel.models.markets import LINE_MARKETS, MARKET_PICKS

FIXTURE_COLUMNS = ["event_id", "competition", "home", "away", "kickoff", "data_origin"]
ODDS_COLUMNS = ["event_id", "market", "line", "pick", "odds", "bookmaker", "retrieved_at", "data_origin"]


@dataclass(frozen=True)
class Fixture:
    event_id: str
    competition: str
    home: str
    away: str
    kickoff: datetime
    data_origin: str


@dataclass(frozen=True)
class OddsQuote:
    event_id: str
    market: str
    line: float | None
    pick: str
    odds: float
    bookmaker: str
    retrieved_at: datetime
    data_origin: str
    bet_builder_group: str | None = None
    bet_builder_odds: float | None = None

    @property
    def market_key(self) -> tuple[str, str, float | None, str]:
        return (self.event_id, self.market, self.line, self.bookmaker)


@dataclass
class MatchContext:
    """Contexto del researcher por partido (solo se usa para incertidumbre y trazabilidad)."""

    event_id: str
    critical_gaps: list[str] = field(default_factory=list)
    fact_ids: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)


def _dt(value: str, where: str) -> datetime:
    try:
        ts = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"{where}: fecha/hora no válida {value!r}") from exc
    if ts.tzinfo is None:
        raise ValueError(f"{where}: la hora debe incluir zona horaria ({value!r})")
    return ts


def _origin(value: str, where: str) -> str:
    v = (value or "").strip()
    if v not in {"real", "synthetic"}:
        raise ValueError(f"{where}: data_origin debe ser real o synthetic")
    return v


def _rows(path: str | Path, required: list[str]) -> list[dict[str, str]]:
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path}: faltan columnas {missing}")
        return list(reader)


def read_fixtures(path: str | Path) -> list[Fixture]:
    out, seen = [], set()
    for n, r in enumerate(_rows(path, FIXTURE_COLUMNS), start=2):
        where = f"{path}:{n}"
        if r["event_id"] in seen:
            raise ValueError(f"{where}: event_id duplicado {r['event_id']}")
        seen.add(r["event_id"])
        out.append(Fixture(r["event_id"].strip(), r["competition"].strip(), r["home"].strip(),
                           r["away"].strip(), _dt(r["kickoff"], where), _origin(r["data_origin"], where)))
    return out


def read_odds(path: str | Path) -> list[OddsQuote]:
    out: list[OddsQuote] = []
    seen: set[tuple[Any, ...]] = set()
    for n, r in enumerate(_rows(path, ODDS_COLUMNS), start=2):
        where = f"{path}:{n}"
        market, pick = r["market"].strip(), r["pick"].strip()
        if market not in MARKET_PICKS:
            raise ValueError(f"{where}: mercado desconocido {market!r}")
        if pick not in MARKET_PICKS[market]:
            raise ValueError(f"{where}: opción {pick!r} no válida para {market}")
        line_raw = (r.get("line") or "").strip()
        line = float(line_raw) if line_raw else None
        if (market in LINE_MARKETS) != (line is not None):
            raise ValueError(f"{where}: línea {'obligatoria' if market in LINE_MARKETS else 'no permitida'} en {market}")
        try:
            odds = float(r["odds"])
        except ValueError as exc:
            raise ValueError(f"{where}: cuota no numérica {r['odds']!r}") from exc
        if not odds > 1.0:
            raise ValueError(f"{where}: cuota {odds} no válida (debe ser > 1)")
        bookmaker = r["bookmaker"].strip()
        if not bookmaker:
            raise ValueError(f"{where}: falta bookmaker")
        bbg = (r.get("bet_builder_group") or "").strip() or None
        bbo_raw = (r.get("bet_builder_odds") or "").strip()
        bbo = float(bbo_raw) if bbo_raw else None
        if (bbg is None) != (bbo is None):
            raise ValueError(f"{where}: bet_builder_group y bet_builder_odds van juntos")
        q = OddsQuote(r["event_id"].strip(), market, line, pick, odds, bookmaker,
                      _dt(r["retrieved_at"], where), _origin(r["data_origin"], where), bbg, bbo)
        key = (q.event_id, market, line, pick, bookmaker, bbg)
        if key in seen:
            raise ValueError(f"{where}: cuota duplicada")
        seen.add(key)
        out.append(q)
    return out


def read_context(path: str | Path | None) -> dict[str, MatchContext]:
    """Lee la salida del researcher (lista de objetos de la Skill sports-data-research)."""
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else [data]
    out = {}
    for item in items:
        facts = item.get("facts", [])
        for f in facts:
            if not f.get("source", {}).get("url") or not f.get("retrieved_at"):
                raise ValueError(f"Hecho sin fuente u hora: {f.get('fact_id')}")
            if not str(f.get("statement", "")).strip():
                raise ValueError(f"Hecho sin enunciado: {f.get('fact_id')}")
        out[item["event_id"]] = MatchContext(
            event_id=item["event_id"],
            critical_gaps=list(item.get("critical_gaps", [])),
            fact_ids=[f["fact_id"] for f in facts],
            sources=[{"name": f["source"]["name"], "url": f["source"]["url"], "retrieved_at": f["retrieved_at"]}
                     for f in facts],
            facts=[{"fact_id": f["fact_id"], "category": f.get("category", "other"), "team": f.get("team"),
                    "statement": f["statement"], "status": f.get("status", "probable"),
                    "source_name": f["source"].get("name", ""), "source_url": f["source"]["url"],
                    "retrieved_at": f["retrieved_at"]} for f in facts],
        )
    return out
