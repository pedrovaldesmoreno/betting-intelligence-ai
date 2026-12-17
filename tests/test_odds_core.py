"""El módulo betintel.odds y el script de la Skill deben dar lo mismo."""

from __future__ import annotations

import pytest

import odds_math as script
from betintel import odds as core

MARKETS = [[2.10, 3.40, 3.60], [1.95, 1.85], [1.25, 6.0, 12.0], [2.0, 2.0]]


@pytest.mark.parametrize("market", MARKETS)
@pytest.mark.parametrize("method", sorted(core.DEVIG_METHODS))
def test_script_and_core_agree(market: list[float], method: str) -> None:
    assert core.DEVIG_METHODS[method](market) == pytest.approx(script.DEVIG_METHODS[method](market))
    assert core.overround(market) == pytest.approx(script.overround(market))
