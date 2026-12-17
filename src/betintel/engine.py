"""Motor de combinadas: enumeración con poda, probabilidad conjunta y ranking.

Una combinada se construye con **unidades** independientes entre sí: una selección
suelta o un grupo "Crear apuesta" de varias selecciones del mismo partido (con precio
dado por la casa). Como cada partido aporta como mucho una unidad, la probabilidad
conjunta es el producto de las probabilidades de las unidades, y la de cada grupo del
mismo partido sale de la matriz de marcadores (sin suponer independencia).
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from betintel import risk

MAX_POOL = 40
MAX_EVALUATED = 200_000


@dataclass(frozen=True)
class Unit:
    unit_id: str
    event_id: str
    selection_ids: tuple[str, ...]
    odds: float
    prob: float
    prob_low: float
    prob_high: float
    is_bet_builder: bool = False

    @property
    def n_legs(self) -> int:
        return len(self.selection_ids)

    @property
    def edge_low(self) -> float:
        return self.prob_low * self.odds - 1.0


@dataclass
class Constraints:
    n_selections: int
    min_matches: int
    max_matches: int
    min_odds: float
    max_odds: float
    target_odds: float | None
    max_legs_per_match: int


@dataclass
class Evaluated:
    units: tuple[Unit, ...]
    total_odds: float
    joint_prob: float
    joint_prob_low: float
    expected_value: float
    expected_value_low: float
    ev_minus_2pts: float
    breakeven_shrink: float
    rejection_reasons: list[str] = field(default_factory=list)

    @property
    def passes(self) -> bool:
        return not self.rejection_reasons

    @property
    def n_legs(self) -> int:
        return sum(u.n_legs for u in self.units)

    def target_distance(self, target: float | None) -> float:
        return 0.0 if target is None else abs(math.log(self.total_odds / target))


@dataclass
class SearchResult:
    evaluated: list[Evaluated]
    n_evaluated: int
    truncated: bool
    pool_size: int


def _enumerate(units: Sequence[Unit], c: Constraints, min_joint: float) -> Iterator[tuple[Unit, ...]]:
    """DFS con poda: la cuota solo sube y la probabilidad solo baja al añadir unidades."""
    chosen: list[Unit] = []
    events: set[str] = set()

    def rec(start: int, legs: int, odds: float, prob: float) -> Iterator[tuple[Unit, ...]]:
        if legs == c.n_selections:
            if c.min_matches <= len(chosen) <= c.max_matches and odds >= c.min_odds:
                yield tuple(chosen)
            return
        if len(chosen) >= c.max_matches:
            return
        for k in range(start, len(units)):
            u = units[k]
            if u.event_id in events or legs + u.n_legs > c.n_selections:
                continue
            new_odds, new_prob = odds * u.odds, prob * u.prob
            if new_odds > c.max_odds or new_prob < min_joint:
                continue
            chosen.append(u)
            events.add(u.event_id)
            yield from rec(k + 1, legs + u.n_legs, new_odds, new_prob)
            chosen.pop()
            events.discard(u.event_id)

    yield from rec(0, 0, 1.0, 1.0)


def evaluate(units: tuple[Unit, ...], profile: risk.RiskProfile) -> Evaluated:
    total_odds = math.prod(u.odds for u in units)
    joint = math.prod(u.prob for u in units)
    # Cota inferior conservadora: producto de las cotas inferiores por unidad.
    joint_low = math.prod(u.prob_low for u in units)
    groups = [risk.Group(u.prob, u.prob_low, u.odds, u.n_legs) for u in units]
    ev_c = risk.ev(joint, total_odds)
    ev_low = risk.ev(joint_low, total_odds)
    ev_m2 = risk.ev_minus_points(groups)
    n_legs = sum(u.n_legs for u in units)
    shrink = risk.breakeven_shrink(joint, total_odds, n_legs)
    reasons = risk.combo_rejections(profile, joint, ev_c, ev_low, ev_m2)
    return Evaluated(units, total_odds, joint, joint_low, ev_c, ev_low, ev_m2, shrink, reasons)


def search(units: Sequence[Unit], c: Constraints, profile: risk.RiskProfile) -> SearchResult:
    """Evalúa todas las combinaciones factibles (hasta ``MAX_EVALUATED``)."""
    units = [u for u in units if u.n_legs <= c.max_legs_per_match]
    # Pool acotado por robustez (EV pesimista), para que la búsqueda sea tratable.
    pool = sorted(units, key=lambda u: (-u.edge_low, u.unit_id))[:MAX_POOL]
    out: list[Evaluated] = []
    n = 0
    truncated = False
    # Poda por probabilidad conjunta: con min_joint_prob del perfil (central).
    for combo in _enumerate(pool, c, profile.min_joint_prob):
        if n >= MAX_EVALUATED:
            truncated = True
            break
        n += 1
        out.append(evaluate(combo, profile))
    return SearchResult(out, n, truncated or len(units) > MAX_POOL, len(pool))


def rank(evaluated: Sequence[Evaluated], target: float | None) -> list[Evaluated]:
    """Orden transparente: EV pesimista ↓, EV central ↓, distancia a la cuota objetivo ↑."""
    return sorted(
        evaluated,
        key=lambda e: (-round(e.expected_value_low, 9), -round(e.expected_value, 9),
                       e.target_distance(target), tuple(u.unit_id for u in e.units)),
    )
