"""Mercados desde la matriz de marcadores: casos calculados a mano."""

from __future__ import annotations

import math

import numpy as np
import pytest

from betintel.models.dixon_coles import score_matrix
from betintel.models.markets import Leg, contradictory, effective_prob, joint_effective_prob, return_matrix, win_prob


def _toy() -> np.ndarray:
    """Matriz 3x3 a mano: P[0,0]=.1 P[1,0]=.2 P[0,1]=.15 P[1,1]=.15 P[2,0]=.1 P[2,1]=.1 P[0,2]=.1 P[2,2]=.05 P[1,2]=.05."""
    m = np.array([[0.10, 0.15, 0.10],
                  [0.20, 0.15, 0.05],
                  [0.10, 0.10, 0.05]])
    assert math.isclose(m.sum(), 1.0)
    return m


def test_match_result_hand_case() -> None:
    m = _toy()
    home = effective_prob(m, Leg("match_result", "home"), 2.0)
    draw = effective_prob(m, Leg("match_result", "draw"), 3.0)
    away = effective_prob(m, Leg("match_result", "away"), 4.0)
    assert home == pytest.approx(0.20 + 0.10 + 0.10)
    assert draw == pytest.approx(0.10 + 0.15 + 0.05)
    assert away == pytest.approx(0.15 + 0.10 + 0.05)
    assert home + draw + away == pytest.approx(1.0)


def test_double_chance_is_sum_of_results() -> None:
    m = score_matrix(1.4, 1.1, -0.05)
    h, d, a = (effective_prob(m, Leg("match_result", p), 2.0) for p in ("home", "draw", "away"))
    assert effective_prob(m, Leg("double_chance", "1X"), 2.0) == pytest.approx(h + d)
    assert effective_prob(m, Leg("double_chance", "12"), 2.0) == pytest.approx(h + a)
    assert effective_prob(m, Leg("double_chance", "X2"), 2.0) == pytest.approx(d + a)


def test_totals_and_btts_hand_case() -> None:
    m = _toy()
    over = effective_prob(m, Leg("total_goals", "over", 2.5), 2.0)
    assert over == pytest.approx(0.05 + 0.10 + 0.05)  # 3+ goles: (1,2) (2,1) (2,2)
    assert effective_prob(m, Leg("total_goals", "under", 2.5), 2.0) == pytest.approx(1 - over)
    assert effective_prob(m, Leg("btts", "yes"), 2.0) == pytest.approx(0.15 + 0.05 + 0.10 + 0.05)


def test_over_under_complementary_on_model_matrix() -> None:
    m = score_matrix(1.6, 1.1)
    for line in (0.5, 1.5, 2.5, 3.5):
        o = effective_prob(m, Leg("total_goals", "over", line), 2.0)
        u = effective_prob(m, Leg("total_goals", "under", line), 2.0)
        assert o + u == pytest.approx(1.0)


def test_asian_handicap_integer_line_has_push() -> None:
    m = _toy()
    odds = 1.9
    r = return_matrix(Leg("asian_handicap", "home", -1.0), odds, 3)
    # gana si i - j > 1: (2,0); empata (devuelve) si i - j == 1: (1,0), (2,1)
    assert r[2, 0] == odds and r[1, 0] == 1.0 and r[2, 1] == 1.0 and r[0, 0] == 0.0
    expected_return = 0.10 * odds + (0.20 + 0.10) * 1.0
    assert effective_prob(m, Leg("asian_handicap", "home", -1.0), odds) == pytest.approx(expected_return / odds)


def test_asian_quarter_line_splits_stake() -> None:
    odds = 2.0
    r = return_matrix(Leg("asian_handicap", "home", -0.75), odds, 4)
    assert r[1, 0] == pytest.approx(0.5 * odds + 0.5 * 1.0)  # gana -0.5, devuelve -1
    assert r[2, 0] == pytest.approx(odds)
    assert r[0, 0] == pytest.approx(0.0)


def test_away_handicap_mirrors_home() -> None:
    m = score_matrix(1.5, 1.2)
    home = effective_prob(m, Leg("asian_handicap", "home", -0.5), 2.0)
    away = effective_prob(m, Leg("asian_handicap", "away", -0.5), 2.0)  # visitante +0.5
    assert home + away == pytest.approx(1.0)
    assert home == pytest.approx(effective_prob(m, Leg("match_result", "home"), 2.0))


def test_team_totals() -> None:
    m = score_matrix(1.5, 0.9)
    p = effective_prob(m, Leg("team_total_goals", "home_over", 0.5), 2.0)
    assert p == pytest.approx(1 - m[0, :].sum())


def test_same_match_joint_is_not_the_product() -> None:
    m = score_matrix(1.6, 1.1)
    home, over = Leg("match_result", "home"), Leg("total_goals", "over", 2.5)
    joint = joint_effective_prob(m, [home, over])
    naive = win_prob(m, home) * win_prob(m, over)
    assert joint == pytest.approx(0.2960, abs=1e-3)  # valor documentado en la Skill
    assert naive == pytest.approx(0.2479, abs=1e-3)
    assert joint > naive


def test_contradictory_legs() -> None:
    m = score_matrix(1.3, 1.2)
    assert contradictory([Leg("total_goals", "over", 2.5), Leg("total_goals", "under", 2.5)], m)
    assert contradictory([Leg("match_result", "home"), Leg("match_result", "away")], m)
    assert not contradictory([Leg("match_result", "home"), Leg("btts", "yes")], m)


def test_same_match_rejects_push_markets() -> None:
    m = score_matrix(1.3, 1.2)
    with pytest.raises(ValueError):
        joint_effective_prob(m, [Leg("asian_handicap", "home", -1.0), Leg("btts", "yes")])


@pytest.mark.parametrize(
    ("market", "pick", "line"),
    [("match_result", "over", None), ("total_goals", "over", None), ("btts", "yes", 2.5),
     ("total_goals", "over", 2.3), ("corners_total", "over", 9.5)],
)
def test_invalid_legs(market: str, pick: str, line: float | None) -> None:
    with pytest.raises(ValueError):
        Leg(market, pick, line)
