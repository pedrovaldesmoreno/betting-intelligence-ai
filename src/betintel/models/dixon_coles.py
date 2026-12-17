"""Modelo de Dixon y Coles (1997) con ponderación temporal.

    λ = exp(home + attack[local] + defence[visitante])   (goles esperados del local)
    μ = exp(attack[visitante] + defence[local])          (goles esperados del visitante)

``defence`` es "debilidad defensiva": más alto = encaja más. Restricción de
identificabilidad: la suma de ``attack`` es 0. Con ``rho = 0`` el modelo es Poisson
independiente (Maher, 1982).

La incertidumbre se estima con la aproximación normal de los parámetros: covarianza =
inversa del Hessiano (diferencias finitas) de la log-verosimilitud ponderada. Con
ponderación temporal es una pseudo-verosimilitud: el intervalo es orientativo y se
evalúa su calibración en la Fase 4.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize
from scipy.special import gammaln

FloatArray = NDArray[np.float64]
MAX_GOALS = 15
RHO_BOUNDS = (-0.3, 0.3)


def tau(i: NDArray[Any], j: NDArray[Any], lam: FloatArray, mu: FloatArray, rho: float) -> FloatArray:
    """Factor de corrección de Dixon-Coles para marcadores bajos."""
    out = np.ones(np.broadcast(i, j, lam, mu).shape)
    out = np.where((i == 0) & (j == 0), 1.0 - lam * mu * rho, out)
    out = np.where((i == 0) & (j == 1), 1.0 + lam * rho, out)
    out = np.where((i == 1) & (j == 0), 1.0 + mu * rho, out)
    out = np.where((i == 1) & (j == 1), 1.0 - rho, out)
    return out


MAX_GOALS_LIMIT = 100


def score_matrix(lam: float, mu: float, rho: float = 0.0, max_goals: int = MAX_GOALS) -> FloatArray:
    """Matriz P[i, j] truncada en ``max_goals`` y renormalizada.

    Si la masa truncada es < 0,999 (goles esperados extremos, p. ej. un ajuste degenerado en
    el backtest), amplía la matriz hasta cubrirla en vez de fallar; las funciones de mercado
    no dependen del tamaño. Por encima de ``MAX_GOALS_LIMIT`` sí es un error.
    """
    if lam <= 0 or mu <= 0:
        raise ValueError("λ y μ deben ser positivos")
    while True:
        k = np.arange(max_goals + 1)
        log_fact = gammaln(k + 1)
        ph = np.exp(k * np.log(lam) - lam - log_fact)
        pa = np.exp(k * np.log(mu) - mu - log_fact)
        m = np.outer(ph, pa)
        i, j = np.meshgrid(k, k, indexing="ij")
        m = m * tau(i, j, np.full_like(m, lam), np.full_like(m, mu), rho)
        m = np.clip(m, 0.0, None)
        total = m.sum()
        if total >= 0.999:
            return m / total
        if max_goals >= MAX_GOALS_LIMIT:
            raise ValueError(f"Matriz truncada con masa {total:.4f} < 0,999 incluso con {max_goals} goles")
        max_goals = min(2 * max_goals, MAX_GOALS_LIMIT)


def time_weights(dates: Sequence[date], as_of: date, xi: float) -> FloatArray:
    """Peso exp(-xi · días) de cada partido respecto a ``as_of``."""
    days = np.array([(as_of - d).days for d in dates], dtype=float)
    if (days < 0).any():
        raise ValueError("Hay partidos posteriores a as_of: fuga de información")
    return np.exp(-xi * days)


@dataclass
class DixonColesModel:
    """Parámetros ajustados y metadatos de trazabilidad."""

    teams: list[str]
    attack: FloatArray
    defence: FloatArray
    home: float
    rho: float
    cov: FloatArray | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------ predicción
    def _idx(self, team: str) -> int:
        try:
            return self.teams.index(team)
        except ValueError as exc:
            raise KeyError(f"Equipo sin datos en el modelo: {team}") from exc

    def promoted_prior(self, n_weakest: int = 3) -> tuple[float, float]:
        """(ataque, defensa) para un equipo sin historial: media de los ``n_weakest`` equipos
        más débiles (menor ataque − defensa). Supuesto: un ascendido rinde como los peores."""
        strength = self.attack - self.defence
        weakest = np.argsort(strength)[:n_weakest]
        return float(self.attack[weakest].mean()), float(self.defence[weakest].mean())

    def _team_params(self, team: str, allow_prior: bool, force_prior: Collection[str] = ()) -> tuple[float, float]:
        if team in force_prior:
            return self.promoted_prior()
        if team in self.teams:
            k = self.teams.index(team)
            return float(self.attack[k]), float(self.defence[k])
        if allow_prior:
            return self.promoted_prior()
        raise KeyError(f"Equipo sin datos en el modelo: {team}")

    def expected_goals(self, home_team: str, away_team: str, allow_prior: bool = False,
                       force_prior: Collection[str] = ()) -> tuple[float, float]:
        """Goles esperados. Con ``allow_prior`` un equipo desconocido usa ``promoted_prior``;
        los equipos de ``force_prior`` (p. ej. con muy pocos partidos) también."""
        ah, dh = self._team_params(home_team, allow_prior, force_prior)
        aa, da = self._team_params(away_team, allow_prior, force_prior)
        return float(np.exp(self.home + ah + da)), float(np.exp(aa + dh))

    def predict_matrix(self, home_team: str, away_team: str, allow_prior: bool = False,
                       force_prior: Collection[str] = ()) -> FloatArray:
        lam, mu = self.expected_goals(home_team, away_team, allow_prior, force_prior)
        return score_matrix(lam, mu, self.rho)

    def sample_matrices(self, home_team: str, away_team: str, n: int, seed: int) -> list[FloatArray]:
        """Matrices de marcadores con parámetros muestreados de N(θ̂, Σ)."""
        if self.cov is None:
            return [self.predict_matrix(home_team, away_team)] * n
        rng = np.random.default_rng(seed)
        theta = _pack(self.attack, self.defence, self.home, self.rho)
        draws = rng.multivariate_normal(theta, self.cov, size=n, method="eigh")
        h, a = self._idx(home_team), self._idx(away_team)
        out = []
        for d in draws:
            att, dfn, home, rho = _unpack(d, len(self.teams))
            rho = float(np.clip(rho, *RHO_BOUNDS))
            lam = float(np.exp(home + att[h] + dfn[a]))
            mu = float(np.exp(att[a] + dfn[h]))
            out.append(score_matrix(lam, mu, rho))
        return out

    # ------------------------------------------------------------------ persistencia
    def to_dict(self) -> dict[str, Any]:
        return {
            "model": "dixon_coles",
            "teams": self.teams,
            "attack": self.attack.tolist(),
            "defence": self.defence.tolist(),
            "home": self.home,
            "rho": self.rho,
            "cov": None if self.cov is None else self.cov.tolist(),
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DixonColesModel:
        if d.get("model") != "dixon_coles":
            raise ValueError("El fichero no es un modelo dixon_coles")
        return cls(
            teams=list(d["teams"]),
            attack=np.asarray(d["attack"], dtype=float),
            defence=np.asarray(d["defence"], dtype=float),
            home=float(d["home"]),
            rho=float(d["rho"]),
            cov=None if d.get("cov") is None else np.asarray(d["cov"], dtype=float),
            meta=dict(d.get("meta", {})),
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> DixonColesModel:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


# ---------------------------------------------------------------------- ajuste

def _pack(att: FloatArray, dfn: FloatArray, home: float, rho: float) -> FloatArray:
    return np.concatenate([att, dfn, [home, rho]])


def _unpack(theta: FloatArray, n: int) -> tuple[FloatArray, FloatArray, float, float]:
    return theta[:n], theta[n:2 * n], float(theta[2 * n]), float(theta[2 * n + 1])


def _free_to_full(free: FloatArray, n: int) -> FloatArray:
    """Parámetros libres (n-1 ataques) → vector completo con Σ attack = 0."""
    att = np.append(free[: n - 1], -free[: n - 1].sum())
    return np.concatenate([att, free[n - 1:]])


def _neg_loglik(theta: FloatArray, hi: NDArray[np.int64], ai: NDArray[np.int64],
                hg: NDArray[np.int64], ag: NDArray[np.int64], w: FloatArray, n: int) -> float:
    att, dfn, home, rho = _unpack(theta, n)
    lam = np.exp(home + att[hi] + dfn[ai])
    mu = np.exp(att[ai] + dfn[hi])
    t = tau(hg, ag, lam, mu, rho)
    if (t <= 0).any():
        return 1e12
    ll = (np.log(t) + hg * np.log(lam) - lam - gammaln(hg + 1)
          + ag * np.log(mu) - mu - gammaln(ag + 1))
    return float(-(w * ll).sum())


def l2_penalty(theta: FloatArray, n: int, l2: float) -> float:
    """``l2/2 · (Σ ataque² + Σ defensa²)``; ventaja local y rho no se penalizan."""
    if l2 == 0.0:
        return 0.0
    return float(0.5 * l2 * (theta[: 2 * n] ** 2).sum())


def _hessian(f: Any, x: FloatArray, eps: float = 1e-4) -> FloatArray:
    n = x.size
    h = np.zeros((n, n))
    fx = f(x)
    for a in range(n):
        for b in range(a, n):
            xpp, xpm, xmp, xmm = x.copy(), x.copy(), x.copy(), x.copy()
            xpp[a] += eps; xpp[b] += eps
            xpm[a] += eps; xpm[b] -= eps
            xmp[a] -= eps; xmp[b] += eps
            xmm[a] -= eps; xmm[b] -= eps
            if a == b:
                xp, xm = x.copy(), x.copy()
                xp[a] += eps; xm[a] -= eps
                h[a, a] = (f(xp) - 2 * fx + f(xm)) / eps**2
            else:
                h[a, b] = h[b, a] = (f(xpp) - f(xpm) - f(xmp) + f(xmm)) / (4 * eps**2)
    return h


def fit_dixon_coles(
    home_teams: Sequence[str],
    away_teams: Sequence[str],
    home_goals: Sequence[int],
    away_goals: Sequence[int],
    dates: Sequence[date],
    as_of: date,
    xi: float = 0.0019,
    l2: float = 0.0,
    fit_rho: bool = True,
    estimate_uncertainty: bool = True,
    meta: dict[str, Any] | None = None,
) -> DixonColesModel:
    """Ajusta el modelo por máxima verosimilitud ponderada.

    Solo usa partidos con fecha < ``as_of`` (si hay alguno igual o posterior, error).
    ``xi`` por defecto ≈ semivida de 1 año; se elegirá por validación temporal (Fase 4).
    ``l2`` > 0 encoge ataques y defensas hacia 0 (la media de la liga) con la penalización
    ``l2/2 · (Σ ataque² + Σ defensa²)``: estabiliza equipos con pocos partidos o que vuelven
    tras descender. Se elige por validación, como ``xi``.
    """
    if l2 < 0:
        raise ValueError("l2 debe ser ≥ 0")
    if not (len(home_teams) == len(away_teams) == len(home_goals) == len(away_goals) == len(dates)):
        raise ValueError("Las columnas tienen longitudes distintas")
    if any(d >= as_of for d in dates):
        raise ValueError("Hay partidos en o después de as_of: fuga de información")
    teams = sorted(set(home_teams) | set(away_teams))
    n = len(teams)
    if n < 3 or len(home_teams) < 2 * n:
        raise ValueError(f"Datos insuficientes: {len(home_teams)} partidos para {n} equipos")
    pos = {t: k for k, t in enumerate(teams)}
    hi = np.array([pos[t] for t in home_teams])
    ai = np.array([pos[t] for t in away_teams])
    hg = np.asarray(home_goals, dtype=np.int64)
    ag = np.asarray(away_goals, dtype=np.int64)
    w = time_weights(dates, as_of, xi)

    def nll_free(free: FloatArray) -> float:
        full = _free_to_full(free, n)
        if not fit_rho:
            full[-1] = 0.0
        return _neg_loglik(full, hi, ai, hg, ag, w, n) + l2_penalty(full, n, l2)

    x0 = np.concatenate([np.zeros(n - 1), np.zeros(n), [0.25, 0.0]])
    bounds = [(None, None)] * (2 * n - 1) + [(None, None), RHO_BOUNDS if fit_rho else (0.0, 0.0)]
    res = minimize(nll_free, x0, method="L-BFGS-B", bounds=bounds, options={"maxiter": 5000})
    if not res.success:
        raise RuntimeError(f"El ajuste no convergió: {res.message}")
    full = _free_to_full(res.x, n)
    att, dfn, home, rho = _unpack(full, n)

    cov = None
    if estimate_uncertainty:
        k = 2 * n if not fit_rho else 2 * n + 1  # nº de parámetros libres efectivos
        free = res.x[:k]

        def nll_k(x: FloatArray) -> float:
            z = res.x.copy()
            z[:k] = x
            return nll_free(z)

        h = _hessian(nll_k, free)
        try:
            cov_free = np.linalg.inv(h + 1e-9 * np.eye(k))
        except np.linalg.LinAlgError:
            cov_free = np.linalg.pinv(h)
        # Transformación lineal libre → completo (el ataque n-ésimo es -Σ de los demás).
        jac = np.zeros((2 * n + 2, k))
        jac[: n - 1, : n - 1] = np.eye(n - 1)
        jac[n - 1, : n - 1] = -1.0
        jac[n: 2 * n + 1, n - 1: 2 * n] = np.eye(n + 1)
        if fit_rho:
            jac[2 * n + 1, 2 * n] = 1.0
        cov = jac @ cov_free @ jac.T
        cov = (cov + cov.T) / 2.0

    info = {
        "as_of": as_of.isoformat(),
        "xi": xi,
        "l2": l2,
        "n_matches": int(len(hg)),
        "effective_matches": float(w.sum()),
        "team_effective_matches": {t: float(w[(hi == k) | (ai == k)].sum()) for k, t in enumerate(teams)},
        "fit_rho": fit_rho,
        "neg_loglik": float(res.fun),
    }
    info.update(meta or {})
    return DixonColesModel(teams, att, dfn, home, rho, cov, info)
