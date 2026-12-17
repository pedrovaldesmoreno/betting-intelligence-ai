"""Tests del script determinista de cuotas con casos calculados a mano."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

import odds_math as om

MARKET_1X2 = [2.10, 3.40, 3.60]


def test_implied_prob_hand_case() -> None:
    assert om.implied_prob(2.0) == pytest.approx(0.5)
    assert om.implied_prob(4.0) == pytest.approx(0.25)


def test_overround_hand_case() -> None:
    # 1/2.10 + 1/3.40 + 1/3.60 = 0.476190 + 0.294118 + 0.277778 = 1.048086
    assert om.overround(MARKET_1X2) == pytest.approx(0.048086, abs=1e-6)


def test_fair_two_way_market_without_margin_is_unchanged() -> None:
    for method in om.DEVIG_METHODS.values():
        assert method([2.0, 2.0]) == pytest.approx([0.5, 0.5])


@pytest.mark.parametrize("method", sorted(om.DEVIG_METHODS))
def test_devig_sums_to_one_and_preserves_order(method: str) -> None:
    probs = om.DEVIG_METHODS[method](MARKET_1X2)
    assert sum(probs) == pytest.approx(1.0, abs=1e-9)
    assert probs[0] > probs[1] > probs[2]


def test_multiplicative_hand_case() -> None:
    probs = om.devig_multiplicative(MARKET_1X2)
    assert probs[0] == pytest.approx(0.476190 / 1.048086, abs=1e-6)


def test_shin_and_power_move_margin_to_longshots() -> None:
    mult = om.devig_multiplicative(MARKET_1X2)
    for probs in (om.devig_shin(MARKET_1X2), om.devig_power(MARKET_1X2)):
        assert probs[0] > mult[0]  # el favorito recibe más probabilidad
        assert probs[2] < mult[2]  # el menos probable, menos


def test_expected_value_hand_cases() -> None:
    assert om.expected_value(0.5, 2.10) == pytest.approx(0.05)
    assert om.expected_value(0.45, 1.85) == pytest.approx(-0.1675)
    assert om.breakeven_prob(2.5) == pytest.approx(0.4)


@pytest.mark.parametrize("bad", [1.0, 0.5, -2.0, float("nan"), float("inf")])
def test_invalid_odds_rejected(bad: float) -> None:
    with pytest.raises(ValueError):
        om.implied_prob(bad)


def test_invalid_probability_rejected() -> None:
    with pytest.raises(ValueError):
        om.expected_value(1.2, 2.0)


def test_odds_age_requires_timezone() -> None:
    now = datetime(2026, 12, 18, 10, 35, tzinfo=timezone.utc)
    assert om.odds_age_minutes("2026-12-18T11:05:00+01:00", now) == pytest.approx(30.0)
    with pytest.raises(ValueError):
        om.odds_age_minutes("2026-12-18T10:05:00", now)
