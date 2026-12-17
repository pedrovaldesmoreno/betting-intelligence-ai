"""Perfiles de riesgo, sensibilidad y stake."""

from __future__ import annotations

import pytest

from betintel import risk


def _custom(**over: float) -> dict[str, float]:
    base = dict(risk.load_config()["profiles"]["moderate"])
    base.update(over)
    return base


def test_predefined_profiles_load() -> None:
    for name in ("conservative", "moderate", "high"):
        assert risk.get_profile(name).name == name
    with pytest.raises(ValueError):
        risk.get_profile("yolo")


def test_custom_profile_validation() -> None:
    assert risk.get_profile("custom", _custom(max_legs=5)).max_legs == 5
    with pytest.raises(ValueError, match="fuera"):
        risk.get_profile("custom", _custom(stake_pct_bankroll=0.5))
    with pytest.raises(ValueError, match="positivo"):
        risk.get_profile("custom", _custom(min_combo_ev=0.0))
    with pytest.raises(ValueError, match="faltan"):
        risk.get_profile("custom", {"max_legs": 3})
    with pytest.raises(ValueError):
        risk.get_profile("custom", None)


def test_sensitivity_matches_documented_example() -> None:
    # Ejemplo A de risk-assessment/references/sensitivity-examples.md
    groups = [risk.Group(p, p, o, 1) for p, o in ((0.62, 1.0), (0.58, 1.0), (0.60, 5.2))]
    joint = 0.62 * 0.58 * 0.60
    assert risk.ev(joint, 5.2) == pytest.approx(0.121952)
    assert risk.ev_minus_points(groups) == pytest.approx(0.013376)
    assert risk.breakeven_shrink(joint, 5.2, 3) == pytest.approx(0.03763, abs=1e-5)
    assert risk.breakeven_shrink(0.1, 5.0, 2) == 0.0


def test_breakeven_shrink_really_zeroes_ev() -> None:
    p, o, n = 0.30, 4.0, 2
    s = risk.breakeven_shrink(p, o, n)
    assert p * (1 - s) ** n * o == pytest.approx(1.0)


def test_group_minus_points_scales_with_legs() -> None:
    g = [risk.Group(0.4, 0.35, 3.0, 2)]
    assert risk.ev_minus_points(g) == pytest.approx((0.4 - 0.04) * 3.0 - 1)


def test_leg_and_combo_rejections() -> None:
    prof = risk.get_profile("conservative")
    assert risk.leg_rejections(prof, 0.6, 0.57, 0.65, 0.01, 10) == []
    reasons = risk.leg_rejections(prof, 0.5, 0.40, 0.70, -0.1, 45)
    assert len(reasons) == 4
    assert risk.combo_rejections(prof, 0.3, 0.05, 0.01, 0.0) == []
    assert len(risk.combo_rejections(prof, 0.1, 0.01, -0.1, -0.1)) == 4


def test_stake_is_flat_and_respects_limits() -> None:
    prof = risk.get_profile("moderate")
    assert risk.suggested_stake(prof, 1000, None) == 5.0
    assert risk.suggested_stake(prof, 1000, 3) == 3.0
    assert risk.suggested_stake(prof, 800, None) == 4.0  # baja con el bankroll, nunca sube tras pérdidas
    assert risk.suggested_stake(prof, 1000, None, loss_today=50, max_loss_day=50) == 0.0
    assert risk.suggested_stake(prof, 1000, None, loss_month=200, max_loss_month=100) == 0.0
    assert risk.suggested_stake(prof, None, None) is None


def test_uncertainty_levels() -> None:
    assert risk.uncertainty_level([0.05, 0.06]) == "low"
    assert risk.uncertainty_level([0.10, 0.12]) == "medium"
    assert risk.uncertainty_level([0.2]) == "high"
