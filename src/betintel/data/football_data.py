"""Lector de los CSV históricos de football-data.co.uk.

Descarga: https://www.football-data.co.uk/mmz4281/<temporada>/<división>.csv, por
ejemplo ``mmz4281/2425/SP1.csv`` (LaLiga 2024/25). Columnas en ``notes.txt`` de la web.
Solo se descargan ficheros CSV públicos; nada de scraping.
"""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

import pandas as pd

BASE_URL = "https://www.football-data.co.uk/mmz4281"
REQUIRED = ["Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"]
ODDS_COLUMNS = [
    "B365H", "B365D", "B365A", "B365CH", "B365CD", "B365CA",
    "B365>2.5", "B365<2.5", "B365C>2.5", "B365C<2.5",
    "PSH", "PSD", "PSA", "PSCH", "PSCD", "PSCA",
    "P>2.5", "P<2.5", "PC>2.5", "PC<2.5",
    "AHh", "B365AHH", "B365AHA", "B365CAHH", "B365CAHA",
]
STATS_COLUMNS = ["HS", "AS", "HST", "AST", "HC", "AC", "HY", "AY", "HR", "AR"]


def season_url(division: str, season: str) -> str:
    """``season`` con 4 dígitos: '2425' = 2024/25."""
    if len(season) != 4 or not season.isdigit() or int(season[2:]) != (int(season[:2]) + 1) % 100:
        raise ValueError("Temporada en formato '2425' (dos años consecutivos)")
    return f"{BASE_URL}/{season}/{division}.csv"


def download(division: str, season: str, dest_dir: str | Path = "data/raw", timeout: float = 30.0) -> Path:
    """Descarga un CSV a ``dest_dir`` (no sobrescribe si ya existe)."""
    dest = Path(dest_dir) / f"{division}_{season}.csv"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(season_url(division, season), headers={"User-Agent": "betintel/0.2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL fija https)
        dest.write_bytes(resp.read())
    return dest


def sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path: str | Path) -> pd.DataFrame:
    """Lee un CSV y devuelve columnas normalizadas.

    Salida: ``date`` (datetime64), ``division``, ``home``, ``away``, ``hg``, ``ag`` y las
    columnas de cuotas/estadísticas presentes. Filas sin resultado se descartan.
    """
    df = pd.read_csv(path, encoding="latin-1", on_bad_lines="skip")
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"{path}: faltan columnas {missing}")
    df = df.dropna(subset=REQUIRED)
    dates = pd.to_datetime(df["Date"], format="%d/%m/%Y", errors="coerce")
    short = pd.to_datetime(df["Date"], format="%d/%m/%y", errors="coerce")
    df = df.assign(date=dates.fillna(short))
    if df["date"].isna().any():
        raise ValueError(f"{path}: fechas no reconocidas")
    keep = [c for c in ODDS_COLUMNS + STATS_COLUMNS if c in df.columns]
    cols = {
        "date": df["date"],
        "division": df["Div"] if "Div" in df.columns else "",
        "home": df["HomeTeam"].astype(str).str.strip(),
        "away": df["AwayTeam"].astype(str).str.strip(),
        "hg": df["FTHG"].astype(int),
        "ag": df["FTAG"].astype(int),
    }
    cols.update({c: pd.to_numeric(df[c], errors="coerce") for c in keep})
    out = pd.DataFrame(cols)
    return out.sort_values("date", kind="stable").reset_index(drop=True)


def load_many(paths: list[str | Path]) -> pd.DataFrame:
    frames = [load(p) for p in paths]
    return pd.concat(frames, ignore_index=True).sort_values("date", kind="stable").reset_index(drop=True)
