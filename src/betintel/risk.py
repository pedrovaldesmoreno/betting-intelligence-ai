"""Perfiles de riesgo cuantitativos, sensibilidad y stake.

Los umbrales están en ``config/risk_profiles.json``. Ver docs/05-perfiles-de-riesgo.md.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "risk_profiles.json"


@dataclass(frozen=True)
class RiskProfile:
    name: str
    min_leg_model_prob: float
    min_leg_edge_low: float
    max_leg_prob_width: float
    max_legs: int
    max_legs_per_match: int
    min_joint_prob: float
    min_combo_ev: float
    min_combo_ev_low: float
    min_ev_if_probs_minus_2pts: float
    max_odds_age_minutes: float
    stake_pct_bankroll: float


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def get_profile(name: str, custom: dict[str, float] | None = None, config: dict[str, Any] | None = None) -> RiskProfile:
    """Devuelve un perfil predefinido o valida uno personalizado contra ``custom_bounds``."""
    cfg = config or load_config()
    bounds: dict[str, list[float]] = cfg["custom_bounds"]
    if name != "custom":
        if name not in cfg["profiles"]:
            raise ValueError(f"Perfil desconocido: {name}")
        return RiskProfile(name=name, **cfg["profiles"][name])
    if not custom:
        raise ValueError("El perfil personalizado necesita valores")
    missing = set(bounds) - set(custom)
    extra = set(custom) - set(bounds)
    if missing or extra:
        raise ValueError(f"Perfil personalizado: faltan {sorted(missing)}, sobran {sorted(extra)}")
    for k, v in custom.items():
        lo, hi = bounds[k]
        if not lo <= v <= hi:
            raise ValueError(f"{k}={v} fuera de [{lo}, {hi}]")
    if custom["min_combo_ev"] <= 0:
        raise ValueError("min_combo_ev debe ser positivo: una cuota alta no es valor")
    values: dict[str, Any] = dict(custom)
    values["max_legs"] = int(values["max_legs"])
    values["max_legs_per_match"] = int(values["max_legs_per_match"])
    return RiskProfile(name="custom", **values)


# ---------------------------------------------------------------------- métricas

@dataclass(frozen=True)
class Group:
    """Unidad independiente de una combinada: una selección o varias del mismo partido."""

    prob: float          # probabilidad efectiva conjunta del grupo
    prob_low: float
    odds: float          # cuota de la unidad (o precio "Crear apuesta")
    n_legs: int


def ev(prob: float, odds: float) -> float:
    return prob * odds - 1.0


def ev_minus_points(groups: Sequence[Group], points: float = 0.02) -> float:
    """EV si cada selección pierde ``points`` de probabilidad (grupo: ``points`` × nº patas)."""
    p = math.prod(max(0.0, g.prob - points * g.n_legs) for g in groups)
    return p * math.prod(g.odds for g in groups) - 1.0


def breakeven_shrink(joint_prob: float, total_odds: float, n_legs: int) -> float:
    """Reducción relativa uniforme de cada probabilidad que lleva el EV a 0.

    Resuelve (1 - s)^n · p · O = 1. Si el EV ya es ≤ 0 devuelve 0.
    """
    if joint_prob * total_odds <= 1.0:
        return 0.0
    return 1.0 - (1.0 / (joint_prob * total_odds)) ** (1.0 / n_legs)


def uncertainty_level(widths: Sequence[float]) -> str:
    mean = sum(widths) / len(widths)
    return "low" if mean < 0.08 else "medium" if mean < 0.15 else "high"


def leg_rejections(profile: RiskProfile, prob: float, prob_low: float, prob_high: float,
                   edge_low: float, odds_age: float | None) -> list[str]:
    """Motivos por los que una selección no entra en el perfil (lista vacía = válida)."""
    r = []
    if prob < profile.min_leg_model_prob:
        r.append(f"probabilidad {prob:.1%} < {profile.min_leg_model_prob:.0%}")
    if edge_low < profile.min_leg_edge_low:
        r.append(f"EV pesimista {edge_low:+.1%} < {profile.min_leg_edge_low:+.1%}")
    if prob_high - prob_low > profile.max_leg_prob_width:
        r.append(f"incertidumbre {prob_high - prob_low:.2f} > {profile.max_leg_prob_width:.2f}")
    if odds_age is not None and odds_age > profile.max_odds_age_minutes:
        r.append(f"cuota con {odds_age:.0f} min > {profile.max_odds_age_minutes:.0f} min")
    return r


def combo_rejections(profile: RiskProfile, joint: float, ev_c: float, ev_low: float, ev_m2: float) -> list[str]:
    r = []
    if joint < profile.min_joint_prob:
        r.append(f"probabilidad conjunta {joint:.1%} < {profile.min_joint_prob:.1%}")
    if ev_c < profile.min_combo_ev:
        r.append(f"EV {ev_c:+.1%} < mínimo {profile.min_combo_ev:+.1%}")
    if ev_low < profile.min_combo_ev_low:
        r.append(f"EV pesimista {ev_low:+.1%} < {profile.min_combo_ev_low:+.1%}")
    if ev_m2 < profile.min_ev_if_probs_minus_2pts:
        r.append(f"EV con −2 pts {ev_m2:+.1%} < {profile.min_ev_if_probs_minus_2pts:+.1%}")
    return r


def suggested_stake(profile: RiskProfile, bankroll: float | None, max_stake: float | None,
                    loss_today: float = 0.0, max_loss_day: float | None = None,
                    loss_month: float = 0.0, max_loss_month: float | None = None) -> float | None:
    """Stake plano = % del bankroll actual, acotado. 0 si se alcanzó un límite de pérdidas.

    Nunca aumenta tras pérdidas (no hay martingala ni recuperación).
    """
    if bankroll is None:
        return None
    if (max_loss_day is not None and loss_today >= max_loss_day) or (
        max_loss_month is not None and loss_month >= max_loss_month
    ):
        return 0.0
    stake = profile.stake_pct_bankroll * bankroll
    if max_stake is not None:
        stake = min(stake, max_stake)
    return round(stake, 2)
