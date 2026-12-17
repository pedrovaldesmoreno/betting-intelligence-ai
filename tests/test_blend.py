"""Mezcla modelo–mercado: casos a mano y elección del peso."""

from __future__ import annotations

import numpy as np
import pytest

from betintel.models.blend import blend_log_loss, blend_probs, fit_weight


def test_blend_hand_case() -> None:
    pm, pk = np.array([0.8, 0.2]), np.array([0.5, 0.5])
    # w = 0,5: √0,4 = 0,6325 y √0,1 = 0,3162 → normalizado 2/3 y 1/3.
    assert blend_probs(pm, pk, 0.5) == pytest.approx([2 / 3, 1 / 3])
    assert blend_probs(pm, pk, 1.0) == pytest.approx(pm)
    assert blend_probs(pm, pk, 0.0) == pytest.approx(pk)
    with pytest.raises(ValueError):
        blend_probs(pm, pk, 1.5)


def test_blend_rows_sum_to_one() -> None:
    rng = np.random.default_rng(1)
    a, b = rng.dirichlet([2, 2, 2], 50), rng.dirichlet([2, 2, 2], 50)
    assert blend_probs(a, b, 0.3).sum(axis=1) == pytest.approx(np.ones(50))


def test_fit_weight_finds_the_informative_source() -> None:
    rng = np.random.default_rng(7)
    truth = rng.dirichlet([3, 2, 3], 3000)
    y = np.array([rng.choice(3, p=p) for p in truth])
    noise = rng.dirichlet([1, 1, 1], 3000)
    market = 0.9 * truth + 0.1 * noise          # casi la verdad
    model = 0.3 * truth + 0.7 * noise           # mucho ruido
    w = fit_weight(model, market, y)
    assert w < 0.3
    assert blend_log_loss(model, market, y, w) <= blend_log_loss(model, market, y, 0.0) + 1e-9
    w2 = fit_weight(market, model, y)            # papeles cambiados
    assert w2 > 0.7
