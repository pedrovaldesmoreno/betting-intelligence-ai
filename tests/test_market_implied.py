"""Matriz implícita en el mercado: recuperación de parámetros y validación de entradas."""

from __future__ import annotations

import math

import numpy as np
import pytest

from betintel.models.dixon_coles import score_matrix
from betintel.models.market_implied import fit_market_matrix
from betintel.models.markets import Leg, effective_prob


def _truth(lam: float, mu: float, rho: float) -> tuple[tuple[float, float, float], float]:
    m = score_matrix(lam, mu, rho)
    p = (float(np.tril(m, -1).sum()), float(np.trace(m)), float(np.triu(m, 1).sum()))
    return p, effective_prob(m, Leg("total_goals", "over", 2.5), 2.0)


def test_recovers_parameters_with_over_under() -> None:
    p, over = _truth(1.6, 1.1, -0.08)
    fit = fit_market_matrix(p, over)
    assert fit.lam == pytest.approx(1.6, abs=0.01) and fit.mu == pytest.approx(1.1, abs=0.01)
    assert fit.rho == pytest.approx(-0.08, abs=0.01)
    assert fit.max_abs_error < 1e-4


def test_one_x_two_only_fixes_rho_to_zero() -> None:
    p, _ = _truth(1.3, 1.3, 0.0)
    fit = fit_market_matrix(p)
    assert fit.rho == 0.0 and fit.lam == pytest.approx(fit.mu, abs=0.01)
    assert fit.max_abs_error < 1e-4


def test_hand_case_even_match() -> None:
    # Poisson simétrico λ = μ = 1: p(empate) = e^-2 · Σ 1/(k!)² = 0.1353 · 2.2796 = 0.3085.
    d = float(np.exp(-2) * sum(1 / math.factorial(k) ** 2 for k in range(16)))
    assert d == pytest.approx(0.3085, abs=1e-4)
    fit = fit_market_matrix(((1 - d) / 2, d, (1 - d) / 2))
    assert fit.lam == pytest.approx(1.0, abs=0.01) and fit.mu == pytest.approx(1.0, abs=0.01)


def test_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError):
        fit_market_matrix((0.5, 0.3, 0.3))
    with pytest.raises(ValueError):
        fit_market_matrix((0.5, 0.3, 0.2), 1.2)
