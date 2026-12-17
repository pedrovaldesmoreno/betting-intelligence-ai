"""Cálculos deterministas de cuotas: probabilidad implícita, margen, des-margenado y EV.

Solo biblioteca estándar, para poder usarse desde la Skill sin instalar nada.
En la Fase 2 este código se migra a ``betintel.odds`` (mismas firmas y tests).

Uso por línea de comandos::

    python odds_math.py devig --odds 2.10 3.40 3.60 --method shin
    python odds_math.py ev --prob 0.52 --odds 2.05
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable, Sequence
from datetime import datetime, timezone

_TOL = 1e-12
_MAX_ITER = 200


def _check_odds(odds: Sequence[float]) -> None:
    if not odds:
        raise ValueError("Se necesita al menos una cuota")
    for o in odds:
        if not math.isfinite(o) or o <= 1.0:
            raise ValueError(f"Cuota decimal no válida: {o!r} (debe ser > 1)")


def implied_prob(odds: float) -> float:
    """Probabilidad implícita con margen: 1 / cuota."""
    _check_odds([odds])
    return 1.0 / odds


def overround(odds: Sequence[float]) -> float:
    """Margen del operador en un mercado completo: sum(1/cuota) - 1."""
    _check_odds(odds)
    return sum(1.0 / o for o in odds) - 1.0


def _bisect(f: Callable[[float], float], lo: float, hi: float) -> float:
    f_lo = f(lo)
    for _ in range(_MAX_ITER):
        mid = (lo + hi) / 2.0
        f_mid = f(mid)
        if abs(f_mid) < _TOL or (hi - lo) < _TOL:
            return mid
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def devig_multiplicative(odds: Sequence[float]) -> list[float]:
    """Normaliza las implícitas para que sumen 1 (método proporcional)."""
    _check_odds(odds)
    q = [1.0 / o for o in odds]
    s = sum(q)
    return [x / s for x in q]


def devig_power(odds: Sequence[float]) -> list[float]:
    """Busca k tal que sum(q_i ** k) = 1. Corrige parte del sesgo favorito-longshot."""
    _check_odds(odds)
    q = [1.0 / o for o in odds]
    if abs(sum(q) - 1.0) < _TOL:
        return q
    k = _bisect(lambda k: sum(x**k for x in q) - 1.0, 1e-6, 50.0)
    return [x**k for x in q]


def devig_shin(odds: Sequence[float]) -> list[float]:
    """Método de Shin (1993): estima la fracción z de apostantes informados."""
    _check_odds(odds)
    q = [1.0 / o for o in odds]
    s = sum(q)
    if s <= 1.0 + _TOL:
        return [x / s for x in q]

    def probs(z: float) -> list[float]:
        return [
            (math.sqrt(z * z + 4.0 * (1.0 - z) * x * x / s) - z) / (2.0 * (1.0 - z))
            for x in q
        ]

    z = _bisect(lambda z: sum(probs(z)) - 1.0, 0.0, 0.999)
    return probs(z)


DEVIG_METHODS: dict[str, Callable[[Sequence[float]], list[float]]] = {
    "multiplicative": devig_multiplicative,
    "power": devig_power,
    "shin": devig_shin,
}


def expected_value(prob: float, odds: float) -> float:
    """EV por unidad apostada: p * cuota - 1."""
    if not 0.0 <= prob <= 1.0:
        raise ValueError(f"Probabilidad fuera de [0,1]: {prob!r}")
    _check_odds([odds])
    return prob * odds - 1.0


def breakeven_prob(odds: float) -> float:
    """Probabilidad mínima para EV >= 0."""
    return implied_prob(odds)


def odds_age_minutes(retrieved_at: str, now: datetime | None = None) -> float:
    """Minutos desde la consulta de la cuota. Exige ISO 8601 con zona horaria."""
    ts = datetime.fromisoformat(retrieved_at)
    if ts.tzinfo is None:
        raise ValueError("retrieved_at debe incluir zona horaria")
    now = now or datetime.now(timezone.utc)
    return (now - ts).total_seconds() / 60.0


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("devig", help="Des-margenar un mercado completo")
    d.add_argument("--odds", type=float, nargs="+", required=True)
    d.add_argument("--method", choices=sorted(DEVIG_METHODS), default="multiplicative")
    e = sub.add_parser("ev", help="Valor esperado de una selección")
    e.add_argument("--prob", type=float, required=True)
    e.add_argument("--odds", type=float, required=True)
    args = parser.parse_args()

    if args.cmd == "devig":
        out = {
            "odds": args.odds,
            "implied": [implied_prob(o) for o in args.odds],
            "overround": overround(args.odds),
            "method": args.method,
            "fair_probs": DEVIG_METHODS[args.method](args.odds),
        }
    else:
        out = {
            "prob": args.prob,
            "odds": args.odds,
            "expected_value": expected_value(args.prob, args.odds),
            "breakeven_prob": breakeven_prob(args.odds),
        }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    _main()
