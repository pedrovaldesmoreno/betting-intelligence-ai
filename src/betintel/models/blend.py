"""Mezcla logarítmica (pooling geométrico) del modelo con el mercado.

``p ∝ p_modelo^w · p_mercado^(1−w)`` con ``w`` ∈ [0, 1]:

- ``w = 0`` → probabilidades del mercado sin margen (no aporta nada propio).
- ``w = 1`` → solo el modelo.

El mercado de entrada debe ser el disponible en el MOMENTO DE DECIDIR (cuota de apertura o
la introducida por el usuario), nunca la de cierre. ``w`` se elige en un periodo de
validación anterior al de test (``fit_weight``).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize_scalar

FloatArray = NDArray[np.float64]
EPS = 1e-15


def blend_probs(p_model: FloatArray, p_market: FloatArray, w: float) -> FloatArray:
    """Pooling geométrico normalizado por fila. Arrays (n, k) o (k,)."""
    if not 0.0 <= w <= 1.0:
        raise ValueError("w debe estar en [0, 1]")
    lm = np.log(np.clip(np.asarray(p_model, dtype=float), EPS, 1.0))
    lk = np.log(np.clip(np.asarray(p_market, dtype=float), EPS, 1.0))
    z = w * lm + (1.0 - w) * lk
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def blend_log_loss(p_model: FloatArray, p_market: FloatArray, outcome: NDArray[np.int64], w: float) -> float:
    p = blend_probs(p_model, p_market, w)
    return float(-np.log(np.clip(p[np.arange(len(outcome)), outcome], EPS, 1.0)).mean())


def fit_weight(p_model: FloatArray, p_market: FloatArray, outcome: NDArray[np.int64]) -> float:
    """``w`` que minimiza el log loss en los datos dados (usar SOLO datos de validación)."""
    if len(outcome) == 0:
        raise ValueError("Sin partidos para elegir el peso")
    res = minimize_scalar(lambda w: blend_log_loss(p_model, p_market, outcome, w),
                          bounds=(0.0, 1.0), method="bounded", options={"xatol": 1e-4})
    # El optimizador acotado no evalúa los extremos: se comparan explícitamente.
    cands = [float(res.x), 0.0, 1.0]
    return min(cands, key=lambda w: blend_log_loss(p_model, p_market, outcome, w))
