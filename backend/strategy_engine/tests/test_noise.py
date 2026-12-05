import numpy as np

from strategy_engine.model.degradation import _clean, fit_races
from strategy_engine.model.noise import estimate_ar1
from strategy_engine.sim.simulator import Strategy, ar1_noise, draw_scenarios, make_context, simulate
from strategy_engine.tests.conftest import make_lap_table, tiny_model

BPS = {"MEDIUM": 20, "HARD": 30}


def _ar1_laps(phi, sd=0.4, n_races=6, seed=0):
    laps = make_lap_table(n_races=n_races, noise=0.0, seed=seed).sort_values(["session_key", "driver", "lap"])
    rng = np.random.default_rng(seed + 100)
    out = []
    for _, d in laps.groupby(["session_key", "driver", "stint"]):
        z = rng.standard_normal(len(d)) * sd
        e = np.empty(len(d))
        e[0] = z[0]
        for t in range(1, len(d)):
            e[t] = phi * e[t - 1] + np.sqrt(1 - phi ** 2) * z[t]
        out.append(d.assign(lap_time=d.lap_time + e))
    import pandas as pd
    return pd.concat(out, ignore_index=True)


def _estimate(laps):
    clean = _clean(laps)
    return estimate_ar1(clean, fit_races(clean, 0.06, BPS), BPS, 0.06)


def test_recovers_phi_from_synthetic_ar1_laps():
    assert abs(_estimate(_ar1_laps(0.5)) - 0.5) < 0.07


def test_phi_is_zero_for_white_noise():
    assert _estimate(make_lap_table(noise=0.3)) < 0.08


def test_ar1_noise_keeps_marginal_sd_and_lag1():
    z = np.random.default_rng(0).standard_normal((20000, 60))
    e = ar1_noise(z, 0.5)
    assert np.all((e.std(axis=0) > 0.97) & (e.std(axis=0) < 1.03))
    r1 = np.corrcoef(e[:, 30], e[:, 31])[0, 1]
    assert 0.47 < r1 < 0.53
    assert ar1_noise(z, 0.0) is z or np.array_equal(ar1_noise(z, 0.0), z)


def _model(phi, resid=0.5):
    model, facts = tiny_model(resid=resid, sc=0.0)
    model["noise_ar1"] = {"2023-2025": phi}
    return model, facts


def test_ar1_noise_is_shared_across_plans():
    model, facts = _model(0.5)
    ctx = make_context(model, facts, "2023-2025", "monza", n=300, seed=3)
    scen = draw_scenarios(ctx, model)
    a, b = Strategy(("MEDIUM", "HARD"), (20,)), Strategy(("MEDIUM", "HARD"), (30,))
    diff = simulate(a, ctx, model, scen).total - simulate(b, ctx, model, scen).total
    det_model, _ = _model(0.5, resid=0.0)
    det_ctx = make_context(det_model, facts, "2023-2025", "monza", n=300, seed=3)
    det_scen = draw_scenarios(det_ctx, det_model)
    det = simulate(a, det_ctx, det_model, det_scen).total - simulate(b, det_ctx, det_model, det_scen).total
    assert np.allclose(diff, det, atol=1e-9)   # identical noise paths cancel exactly


def test_race_time_spread_grows_with_phi():
    plan = Strategy(("MEDIUM", "HARD"), (25,))
    sds = []
    for phi in (0.0, 0.5):
        model, facts = _model(phi)
        ctx = make_context(model, facts, "2023-2025", "monza", n=4000, seed=1)
        sds.append(simulate(plan, ctx, model, draw_scenarios(ctx, model)).total.std())
    assert sds[1] > 1.5 * sds[0]


def test_simulated_range_is_calibrated_on_its_own_process():
    """Race times drawn from the simulator's own process land inside its p10-p90 about 80% of the time."""
    model, facts = _model(0.6)
    ctx = make_context(model, facts, "2023-2025", "monza", n=6000, seed=5)
    total = simulate(Strategy(("MEDIUM", "HARD"), (25,)), ctx, model, draw_scenarios(ctx, model)).total
    ref, actual = total[:3000], total[3000:]
    lo, hi = np.percentile(ref, [10, 90])
    assert 0.77 < np.mean((actual >= lo) & (actual <= hi)) < 0.83
