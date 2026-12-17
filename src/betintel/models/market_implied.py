"""Matriz de marcadores implícita en el mercado.

Dadas las probabilidades sin margen de 1X2 (y, si existe, de Más/Menos de una línea de
goles), busca los goles esperados ``λ``, ``μ`` (y ``ρ`` de Dixon-Coles si hay O/U) cuya matriz
reproduce esas probabilidades. La matriz permite derivar de forma COHERENTE el resto de
mercados y la probabilidad conjunta de selecciones del mismo partido, sin tratarlas como
independientes.

En el backtest (docs/12) la cuota previa de Pinnacle sin margen fue tan informativa como el
cierre de bet365, por eso es la fuente de probabilidad por defecto del modo mercado.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize

from betintel.models.dixon_coles import RHO_BOUNDS, score_matrix
from betintel.models.markets import Leg, effective_prob

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class MarketFit:
    lam: float
    mu: float
    rho: float
    matrix: FloatArray
    max_abs_error: float  # mayor diferencia entre la probabilidad del mercado y la de la matriz


def _probs(lam: float, mu: float, rho: float, line: float | None) -> tuple[FloatArray, float | None]:
    m = score_matrix(lam, mu, rho)
    p1x2 = np.array([np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()])
    over = None if line is None else effective_prob(m, Leg("total_goals", "over", line), 2.0)
    return p1x2, over


def fit_market_matrix(p_1x2: tuple[float, float, float], p_over: float | None = None,
                      line: float = 2.5) -> MarketFit:
    """Ajuste por mínimos cuadrados. Sin O/U, ``ρ`` = 0 (2 ecuaciones, 2 incógnitas)."""
    target = np.asarray(p_1x2, dtype=float)
    if target.shape != (3,) or abs(target.sum() - 1.0) > 1e-6 or (target <= 0).any():
        raise ValueError("p_1x2 debe tener 3 probabilidades positivas que sumen 1")
    if p_over is not None and not 0.0 < p_over < 1.0:
        raise ValueError("p_over debe estar en (0, 1)")
    use_ou = p_over is not None
    ln = line if use_ou else None

    def loss(x: FloatArray) -> float:
        lam, mu = float(np.exp(x[0])), float(np.exp(x[1]))
        rho = float(x[2]) if use_ou else 0.0
        try:
            p, over = _probs(lam, mu, rho, ln)
        except ValueError:
            return 1e6
        err = float(((p - target) ** 2).sum())
        if use_ou:
            assert over is not None and p_over is not None
            err += (over - p_over) ** 2
        return err

    x0 = np.array([np.log(1.4), np.log(1.1), 0.0])
    bounds = [(np.log(0.05), np.log(8.0)), (np.log(0.05), np.log(8.0)), RHO_BOUNDS if use_ou else (0.0, 0.0)]
    res = minimize(loss, x0, method="L-BFGS-B", bounds=bounds, options={"ftol": 1e-14, "gtol": 1e-10})
    lam, mu = float(np.exp(res.x[0])), float(np.exp(res.x[1]))
    rho = float(res.x[2]) if use_ou else 0.0
    p, over = _probs(lam, mu, rho, ln)
    errs = list(np.abs(p - target))
    if use_ou:
        assert over is not None and p_over is not None
        errs.append(abs(over - p_over))
    return MarketFit(lam, mu, rho, score_matrix(lam, mu, rho), float(max(errs)))
