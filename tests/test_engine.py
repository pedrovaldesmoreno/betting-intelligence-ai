"""Motor de combinadas: restricciones, poda y orden."""

from __future__ import annotations

import itertools
import math

import pytest

from betintel import engine, risk

PROFILE = risk.get_profile("high")


def _units() -> list[engine.Unit]:
    data = [  # id, evento, cuota, p, p_low
        ("A", "E1", 1.8, 0.62, 0.58), ("B", "E1", 2.1, 0.50, 0.46), ("C", "E2", 2.0, 0.55, 0.50),
        ("D", "E3", 1.5, 0.70, 0.66), ("E", "E4", 3.0, 0.36, 0.30), ("F", "E5", 1.3, 0.80, 0.77),
    ]
    return [engine.Unit(i, e, (i,), o, p, lo, min(1, p + 0.05)) for i, e, o, p, lo in data]


def _cons(**kw) -> engine.Constraints:
    base = dict(n_selections=2, min_matches=1, max_matches=10, min_odds=1.0001, max_odds=1000.0,
                target_odds=None, max_legs_per_match=1)
    base.update(kw)
    return engine.Constraints(**base)


def test_respects_selection_count_events_and_odds_range() -> None:
    res = engine.search(_units(), _cons(n_selections=3, min_odds=3.0, max_odds=6.0), PROFILE)
    assert res.n_evaluated > 0
    for e in res.evaluated:
        assert e.n_legs == 3
        assert 3.0 <= e.total_odds <= 6.0
        events = [u.event_id for u in e.units]
        assert len(events) == len(set(events))


def test_matches_brute_force() -> None:
    units = _units()
    cons = _cons(n_selections=2, min_odds=2.5, max_odds=5.0)
    expected = set()
    for a, b in itertools.combinations(units, 2):
        o = a.odds * b.odds
        if a.event_id != b.event_id and 2.5 <= o <= 5.0 and a.prob * b.prob >= PROFILE.min_joint_prob:
            expected.add(frozenset((a.unit_id, b.unit_id)))
    got = {frozenset(u.unit_id for u in e.units) for e in engine.search(units, cons, PROFILE).evaluated}
    assert got == expected


def test_evaluation_math() -> None:
    a, c = _units()[0], _units()[2]
    e = engine.evaluate((a, c), PROFILE)
    assert e.total_odds == pytest.approx(3.6)
    assert e.joint_prob == pytest.approx(0.62 * 0.55)
    assert e.joint_prob_low == pytest.approx(0.58 * 0.50)
    assert e.expected_value == pytest.approx(0.62 * 0.55 * 3.6 - 1)


def test_max_matches_and_min_matches() -> None:
    res = engine.search(_units(), _cons(n_selections=2, max_matches=1), PROFILE)
    assert res.n_evaluated == 0  # 2 selecciones sueltas necesitan 2 partidos


def test_builder_unit_counts_its_legs() -> None:
    builder = engine.Unit("E1:G1", "E1", ("A", "B"), 3.2, 0.33, 0.29, 0.37, True)
    units = [builder] + _units()[2:]
    res = engine.search(units, _cons(n_selections=3, max_legs_per_match=2), PROFILE)
    with_builder = [e for e in res.evaluated if builder in e.units]
    assert with_builder and all(e.n_legs == 3 and len(e.units) == 2 for e in with_builder)
    res1 = engine.search(units, _cons(n_selections=3, max_legs_per_match=1), PROFILE)
    assert all(builder not in e.units for e in res1.evaluated)


def test_rank_orders_by_pessimistic_ev_then_target() -> None:
    res = engine.search(_units(), _cons(), PROFILE)
    ranked = engine.rank(res.evaluated, target=3.0)
    lows = [e.expected_value_low for e in ranked]
    assert lows == sorted(lows, reverse=True)


def test_high_odds_is_not_value() -> None:
    # Cuota alta con probabilidad baja → EV negativo → rechazada aunque cumpla el rango.
    u1 = engine.Unit("X", "E9", ("X",), 6.0, 0.12, 0.10, 0.14)
    u2 = engine.Unit("Y", "E8", ("Y",), 5.0, 0.15, 0.13, 0.17)
    e = engine.evaluate((u1, u2), PROFILE)
    assert e.total_odds == 30.0
    assert e.expected_value < 0 and not e.passes
    assert math.isclose(e.joint_prob, 0.018)
