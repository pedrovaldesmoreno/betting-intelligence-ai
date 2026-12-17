"""Ajuste de Dixon-Coles: recuperación de parámetros, equivalencia con GLM y fugas."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from betintel.models.dixon_coles import DixonColesModel, fit_dixon_coles, score_matrix, tau, time_weights


def test_score_matrix_sums_to_one_and_rho_zero_is_poisson() -> None:
    from scipy.stats import poisson

    m = score_matrix(1.4, 1.1, 0.0)
    assert m.sum() == pytest.approx(1.0)
    assert m[2, 1] == pytest.approx(poisson.pmf(2, 1.4) * poisson.pmf(1, 1.1), rel=1e-6)


def test_tau_hand_values() -> None:
    lam, mu, rho = np.array(1.2), np.array(0.9), -0.1
    assert tau(np.array(0), np.array(0), lam, mu, rho) == pytest.approx(1 - 1.2 * 0.9 * -0.1)
    assert tau(np.array(0), np.array(1), lam, mu, rho) == pytest.approx(1 + 1.2 * -0.1)
    assert tau(np.array(1), np.array(0), lam, mu, rho) == pytest.approx(1 + 0.9 * -0.1)
    assert tau(np.array(1), np.array(1), lam, mu, rho) == pytest.approx(1.1)
    assert tau(np.array(2), np.array(3), lam, mu, rho) == pytest.approx(1.0)


def test_negative_rho_raises_draw_probability() -> None:
    base, dc = score_matrix(1.3, 1.1, 0.0), score_matrix(1.3, 1.1, -0.1)
    assert np.trace(dc) > np.trace(base)


def test_time_weights_and_leakage_guard() -> None:
    w = time_weights([date(2025, 1, 1), date(2024, 1, 2)], date(2025, 1, 2), 0.01)
    assert w[0] == pytest.approx(np.exp(-0.01))
    with pytest.raises(ValueError):
        time_weights([date(2025, 1, 3)], date(2025, 1, 2), 0.01)


def test_fit_refuses_future_matches(synthetic_world) -> None:
    h = synthetic_world["hist"]
    with pytest.raises(ValueError, match="fuga"):
        fit_dixon_coles(h["home"].tolist(), h["away"].tolist(), h["hg"].tolist(), h["ag"].tolist(),
                        [d.date() for d in h["date"]], as_of=h["date"].iloc[-1].date())


def test_parameter_recovery(synthetic_world) -> None:
    params, model = synthetic_world["params"], synthetic_world["model"]
    order = [model.teams.index(t) for t in params["teams"]]
    assert np.corrcoef(model.attack[order], params["attack"])[0, 1] > 0.85
    assert model.home == pytest.approx(params["home"], abs=0.1)
    assert abs(model.attack.sum()) < 1e-9


def test_rho_zero_matches_statsmodels_poisson_glm(synthetic_world) -> None:
    import statsmodels.api as sm

    h = synthetic_world["hist"]
    as_of = h["date"].max().date() + timedelta(days=1)
    m0 = fit_dixon_coles(h["home"].tolist(), h["away"].tolist(), h["hg"].tolist(), h["ag"].tolist(),
                         [d.date() for d in h["date"]], as_of=as_of, xi=0.0, fit_rho=False,
                         estimate_uncertainty=False)
    long = pd.concat([
        pd.DataFrame({"goals": h["hg"], "team": h["home"], "opp": h["away"], "home": 1}),
        pd.DataFrame({"goals": h["ag"], "team": h["away"], "opp": h["home"], "home": 0}),
    ])
    glm = sm.GLM.from_formula("goals ~ home + C(team) + C(opp)", data=long, family=sm.families.Poisson()).fit()
    t1, t2 = m0.teams[0], m0.teams[5]
    lam_glm = glm.predict(pd.DataFrame([{"team": t1, "opp": t2, "home": 1}])).iloc[0]
    mu_glm = glm.predict(pd.DataFrame([{"team": t2, "opp": t1, "home": 0}])).iloc[0]
    lam, mu = m0.expected_goals(t1, t2)
    assert lam == pytest.approx(lam_glm, rel=1e-3)
    assert mu == pytest.approx(mu_glm, rel=1e-3)


def test_uncertainty_and_sampling(synthetic_world) -> None:
    model = synthetic_world["model"]
    assert model.cov is not None and np.all(np.diag(model.cov) > 0)
    t1, t2 = model.teams[0], model.teams[1]
    a = model.sample_matrices(t1, t2, 20, seed=1)
    b = model.sample_matrices(t1, t2, 20, seed=1)
    assert all(np.allclose(x, y) for x, y in zip(a, b))  # reproducible con semilla
    homes = [np.tril(m, -1).sum() for m in a]
    assert np.std(homes) > 0


def test_unknown_team_raises(synthetic_world) -> None:
    with pytest.raises(KeyError):
        synthetic_world["model"].expected_goals("Equipo inexistente", synthetic_world["model"].teams[0])


def test_save_and_load_roundtrip(synthetic_world, tmp_path) -> None:
    model = synthetic_world["model"]
    model.save(tmp_path / "m.json")
    loaded = DixonColesModel.load(tmp_path / "m.json")
    t1, t2 = model.teams[2], model.teams[3]
    assert loaded.expected_goals(t1, t2) == pytest.approx(model.expected_goals(t1, t2))
    with pytest.raises(ValueError):
        DixonColesModel.from_dict({"model": "otro"})


def test_insufficient_data() -> None:
    with pytest.raises(ValueError, match="insuficientes"):
        fit_dixon_coles(["A", "B"], ["B", "C"], [1, 0], [0, 2], [date(2025, 1, 1)] * 2, as_of=date(2025, 2, 1))


def test_l2_penalty_hand_value() -> None:
    from betintel.models.dixon_coles import l2_penalty

    # n = 2: ataques [0.3, -0.3], defensas [0.1, -0.2], ventaja 0.25 y rho -0.1 no cuentan.
    theta = np.array([0.3, -0.3, 0.1, -0.2, 0.25, -0.1])
    # 0.5 · 2 · (0.09 + 0.09 + 0.01 + 0.04) = 0.23
    assert l2_penalty(theta, 2, 2.0) == pytest.approx(0.23)
    assert l2_penalty(theta, 2, 0.0) == 0.0


def test_l2_shrinks_team_parameters(synthetic_world) -> None:
    h = synthetic_world["hist"]
    args = (h["home"].tolist(), h["away"].tolist(), h["hg"].tolist(), h["ag"].tolist(),
            [d.date() for d in h["date"]], synthetic_world["day"])
    free = synthetic_world["model"]
    mild = fit_dixon_coles(*args, l2=5.0, estimate_uncertainty=False)
    huge = fit_dixon_coles(*args, l2=1e6, estimate_uncertainty=False)
    spread = lambda m: float(np.abs(m.attack).sum() + np.abs(m.defence).sum())  # noqa: E731
    assert spread(huge) < 1e-3 < spread(mild) < spread(free)
    assert mild.meta["l2"] == 5.0
    with pytest.raises(ValueError):
        fit_dixon_coles(*args, l2=-1.0)


def test_score_matrix_grows_for_extreme_rates() -> None:
    m = score_matrix(12.0, 0.5, 0.0)
    assert m.shape[0] > 16 and m.sum() == pytest.approx(1.0)
    # Media de goles del local ≈ λ (la truncadura ya no recorta masa apreciable).
    assert (np.arange(m.shape[0]) * m.sum(axis=1)).sum() == pytest.approx(12.0, abs=0.02)
    assert score_matrix(1.4, 1.1, -0.05).shape == (16, 16)
    with pytest.raises(ValueError):
        score_matrix(500.0, 1.0)


def test_force_prior_and_team_effective_matches(synthetic_world) -> None:
    model = synthetic_world["model"]
    eff = model.meta["team_effective_matches"]
    assert set(eff) == set(model.teams) and all(v > 0 for v in eff.values())
    h, a = model.teams[0], model.teams[1]
    assert model.expected_goals(h, a, force_prior={h}) != model.expected_goals(h, a)
    ap, dp = model.promoted_prior()
    lam, _ = model.expected_goals(h, a, force_prior={h})
    assert lam == pytest.approx(np.exp(model.home + ap + model.defence[1]))
