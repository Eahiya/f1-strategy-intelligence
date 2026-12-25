import numpy as np
import pandas as pd
import pytest

from strategy_engine.model import hierarchy
from strategy_engine.model.hierarchy import fit_hierarchy

pytestmark = pytest.mark.slow  # every test here runs NUTS


@pytest.fixture(autouse=True)
def _fitting_defaults():
    saved = dict(hierarchy.SETTINGS)
    hierarchy.SETTINGS.update(warmup=300, samples=300)
    yield
    hierarchy.SETTINGS.update(saved)


def _synthetic(seed=0, sigma_season=0.005, tau_circuit=0.01, races=None, se_range=(0.002, 0.02)):
    """Two grades under one label, circuits with known means, races drawn around them."""
    rng = np.random.default_rng(seed)
    grade_mean = {"C2": 0.04, "C3": 0.06}
    races = races or {f"c{i}": ("C2" if i % 2 else "C3", 5) for i in range(10)}
    rows, truth = [], {}
    for c, (key, n) in races.items():
        mu_c = grade_mean[key] + tau_circuit * rng.standard_normal()
        truth[c] = mu_c
        for _ in range(n):
            se = rng.uniform(*se_range)
            theta = mu_c + sigma_season * rng.standard_normal()
            rows.append(dict(circuit=c, label="MEDIUM", key=key, y=theta + se * rng.standard_normal(), se=se))
    return pd.DataFrame(rows), truth


def test_recovers_group_and_circuit_means():
    obs, truth = _synthetic()
    fit = fit_hierarchy(obs, seed=1)
    assert abs(fit.group_mean["C3"] - 0.06) < 0.006
    err = [abs(fit.circuit_mean[(c, "MEDIUM")] - mu) for c, mu in truth.items()]
    raw = [abs(obs[obs.circuit == c].y.mean() - mu) for c, mu in truth.items()]
    assert np.mean(err) < 0.006 and max(err) < 0.012
    assert np.mean(err) < np.mean(raw)  # pooling beats each circuit's own average


def test_noisy_single_race_is_shrunk_more_than_precise_circuit():
    obs, _ = _synthetic()
    noisy = pd.DataFrame([dict(circuit="lone", label="MEDIUM", key="C3", y=0.09, se=0.05)])
    precise = pd.DataFrame([dict(circuit="sharp", label="MEDIUM", key="C3", y=0.07 + 0.001 * i, se=0.002)
                            for i in range(6)])
    fit = fit_hierarchy(pd.concat([obs, noisy, precise], ignore_index=True), seed=2)
    assert fit.weight_local[("lone", "MEDIUM")] < 0.3
    assert fit.weight_local[("sharp", "MEDIUM")] > 0.7


def test_single_race_circuit_is_finite_and_shrunk():
    obs, _ = _synthetic()
    lone = pd.DataFrame([dict(circuit="lone", label="MEDIUM", key="C3", y=0.2, se=0.03)])
    fit = fit_hierarchy(pd.concat([obs, lone], ignore_index=True), seed=3)
    m = fit.circuit_mean[("lone", "MEDIUM")]
    assert np.isfinite(m) and 0.06 < m < 0.2
    assert np.all(np.isfinite(fit.draws[("lone", "MEDIUM")]))


def test_predictive_draws_reflect_season_spread():
    obs, _ = _synthetic(sigma_season=0.02, se_range=(0.001, 0.002), races={"a": ("C3", 6), "b": ("C2", 6),
                                                                          "c": ("C3", 6), "d": ("C2", 6)})
    fit = fit_hierarchy(obs, seed=4)
    assert np.std(fit.draws[("a", "MEDIUM")]) > 0.012


def test_reproducible_with_seed():
    obs, _ = _synthetic()
    a = fit_hierarchy(obs, seed=5)
    b = fit_hierarchy(obs, seed=5)
    assert a.circuit_mean == b.circuit_mean


def test_draws_have_requested_length():
    obs, _ = _synthetic()
    fit = fit_hierarchy(obs, seed=6, n_draws=123)
    assert all(len(d) == 123 for d in fit.draws.values())
    assert fit.rhat_max <= 1.05


def test_repeated_fits_do_not_accumulate_compiled_code():
    """Every NUTS run compiles afresh; without clearing JAX's caches each fit leaked ~600 memory mappings, and a
    long process (the test suite, a backtest worker) aborted at the kernel's mapping limit."""
    obs, _ = _synthetic()
    maps = lambda: sum(1 for _ in open("/proc/self/maps"))  # noqa: E731
    fit_hierarchy(obs, seed=7)
    before = maps()
    for s in (8, 9):
        fit_hierarchy(obs, seed=s)
    assert maps() - before < 100


def test_era_of_single_race_circuits_with_carried_season_prior():
    """Every 2026 circuit has one race: season spread is unidentified and comes from the earlier era's prior."""
    obs, _ = _synthetic(races={f"c{i}": ("C2" if i % 2 else "C3", 1) for i in range(12)})
    fit = fit_hierarchy(obs, seed=8, sigma_prior=(0.005, 0.002))
    assert fit.rhat_max <= 1.05
    assert all(np.all(np.isfinite(d)) for d in fit.draws.values())
    assert 0.002 < fit.sigma_season[0] < 0.01      # stays near the carried prior
    assert all(0.0 <= w <= 1.0 for w in fit.weight_local.values())
