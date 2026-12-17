"""Mercados de fútbol a partir de la matriz de marcadores.

Convención de la matriz: ``P[i, j]`` = probabilidad de que el local marque ``i`` y el
visitante ``j``. Cada selección se representa como una matriz de **retorno por unidad
apostada** ``R[i, j]`` (cuota si gana, 1 si se devuelve, 0 si pierde, valores
intermedios en líneas de cuarto). Así se tratan igual mercados binarios y hándicap
asiático, y la probabilidad conjunta del mismo partido es exacta.

Convención de líneas:

- ``total_goals``: línea de goles totales (2.5, 2.25…).
- ``team_total_goals``: línea de goles del equipo indicado en ``pick``.
- ``asian_handicap``: ``line`` es SIEMPRE el hándicap del equipo local (p. ej. -0.75).
  ``pick="away"`` recibe el hándicap opuesto.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]

MARKET_PICKS: dict[str, tuple[str, ...]] = {
    "match_result": ("home", "draw", "away"),
    "double_chance": ("1X", "12", "X2"),
    "total_goals": ("over", "under"),
    "btts": ("yes", "no"),
    "asian_handicap": ("home", "away"),
    "team_total_goals": ("home_over", "home_under", "away_over", "away_under"),
}
LINE_MARKETS = {"total_goals", "asian_handicap", "team_total_goals"}
BINARY_MARKETS = {"match_result", "double_chance", "btts"}


@dataclass(frozen=True)
class Leg:
    """Una selección sobre un partido: mercado, opción y línea (si aplica)."""

    market: str
    pick: str
    line: float | None = None

    def __post_init__(self) -> None:
        if self.market not in MARKET_PICKS:
            raise ValueError(f"Mercado no soportado por la matriz de marcadores: {self.market}")
        if self.pick not in MARKET_PICKS[self.market]:
            raise ValueError(f"Opción {self.pick!r} no válida para {self.market}")
        needs_line = self.market in LINE_MARKETS
        if needs_line and self.line is None:
            raise ValueError(f"{self.market} necesita línea")
        if not needs_line and self.line is not None:
            raise ValueError(f"{self.market} no admite línea")
        if needs_line and (round(self.line * 4) != self.line * 4):  # type: ignore[operator]
            raise ValueError(f"Línea no válida (múltiplo de 0,25): {self.line}")

    @property
    def is_binary(self) -> bool:
        """True si no puede haber devolución ni medio resultado."""
        if self.market in BINARY_MARKETS:
            return True
        assert self.line is not None
        return (self.line * 2) % 2 == 1  # líneas x.5


def _grid(size: int) -> tuple[FloatArray, FloatArray]:
    i, j = np.meshgrid(np.arange(size), np.arange(size), indexing="ij")
    return i.astype(float), j.astype(float)


def _asian_return(margin: FloatArray, odds: float) -> FloatArray:
    """Retorno por unidad dado el margen (resultado ajustado por la línea)."""
    return np.where(margin > 0, odds, np.where(margin == 0, 1.0, 0.0))


def _line_return(base: FloatArray, line: float, odds: float) -> FloatArray:
    """``base`` = diferencia de goles a superar; ``line`` se suma. Maneja cuartos."""
    if (line * 4) % 2 == 1:  # línea de cuarto: mitad a cada línea adyacente
        return 0.5 * (_asian_return(base + line - 0.25, odds) + _asian_return(base + line + 0.25, odds))
    return _asian_return(base + line, odds)


def return_matrix(leg: Leg, odds: float, size: int) -> FloatArray:
    """Matriz de retorno por unidad apostada para cada marcador."""
    i, j = _grid(size)
    m, p = leg.market, leg.pick
    if m == "match_result":
        mask = {"home": i > j, "draw": i == j, "away": i < j}[p]
        return np.where(mask, odds, 0.0)
    if m == "double_chance":
        mask = {"1X": i >= j, "12": i != j, "X2": i <= j}[p]
        return np.where(mask, odds, 0.0)
    if m == "btts":
        both = (i >= 1) & (j >= 1)
        return np.where(both if p == "yes" else ~both, odds, 0.0)
    assert leg.line is not None
    if m == "total_goals":
        goals = i + j
        return _line_return(goals, -leg.line, odds) if p == "over" else _line_return(-goals, leg.line, odds)
    if m == "team_total_goals":
        goals = i if p.startswith("home") else j
        return _line_return(goals, -leg.line, odds) if p.endswith("over") else _line_return(-goals, leg.line, odds)
    if m == "asian_handicap":
        diff = i - j if p == "home" else j - i
        line = leg.line if p == "home" else -leg.line
        return _line_return(diff, line, odds)
    raise ValueError(m)  # pragma: no cover


def effective_prob(matrix: FloatArray, leg: Leg, odds: float) -> float:
    """Probabilidad efectiva: E[retorno] / cuota. En mercados binarios = P(gana)."""
    return float((matrix * return_matrix(leg, odds, matrix.shape[0])).sum() / odds)


def win_prob(matrix: FloatArray, leg: Leg) -> float:
    """Probabilidad de ganar (sin contar devoluciones). Para informar, no para el EV."""
    r = return_matrix(leg, 2.0, matrix.shape[0])
    return float(matrix[r >= 2.0].sum())


def joint_effective_prob(matrix: FloatArray, legs: Sequence[Leg]) -> float:
    """Probabilidad conjunta exacta de varias selecciones binarias del MISMO partido."""
    if not legs:
        raise ValueError("Se necesita al menos una selección")
    if not all(leg.is_binary for leg in legs):
        raise ValueError("Las combinaciones del mismo partido solo admiten mercados sin devolución")
    mask = np.ones_like(matrix, dtype=bool)
    for leg in legs:
        mask &= return_matrix(leg, 2.0, matrix.shape[0]) > 0
    return float(matrix[mask].sum())


def contradictory(legs: Sequence[Leg], matrix: FloatArray) -> bool:
    """True si las selecciones no pueden ganar a la vez (conjunta = 0)."""
    return joint_effective_prob(matrix, legs) <= 1e-12
