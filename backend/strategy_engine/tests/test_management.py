import numpy as np
import pandas as pd

from strategy_engine.model.degradation import _clean, fit_races
from strategy_engine.model.management import estimate_management
from strategy_engine.sim.simulator import (Strategy, draw_scenarios, make_context, simulate, wear_multiplier)
from strategy_engine.tests.conftest import make_lap_table, tiny_model

LINEAR = {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.0, breakpoint=45),
          "HARD": dict(offset=0.6, b1=0.03, b2=0.0, breakpoint=45)}
BPS = {"MEDIUM": 45, "HARD": 45}


def _managed_table(m, n_races=8, noise=0.05):
    """Two-stint races with first stints of 10-40 laps; each stint's wear is scaled by exp(-m(L-20)/10)."""
    races = [make_lap_table(params=LINEAR, n_races=1, seed=r, session_offset=10 * r, noise=noise,
                            stints_override=lambda d, r=r: ((("MEDIUM", "HARD") if d % 2 else ("HARD", "MEDIUM")),
                                                            10 + (3 * d + 5 * r) % 31))
             for r in range(n_races)]
    laps = pd.concat(races, ignore_index=True)
    span = laps.groupby(["session_key", "driver", "stint"]).lap
    L = span.transform("max") - span.transform("min") + 1
    b1 = laps.compound.map({k: v["b1"] for k, v in LINEAR.items()})
    laps["lap_time"] += (np.exp(-m * (L - 20) / 10) - 1) * b1 * laps.tire_age
    return laps


def _estimate(laps, bps=BPS):
    clean = _clean(laps)
    return estimate_management(clean, fit_races(clean, 0.06, bps), bps, 0.06)


def test_recovers_management_from_synthetic_stints():
    m, ci = _estimate(_managed_table(0.3))
    assert abs(m - 0.3) < 0.08
    assert ci[0] < m < ci[1]


def test_management_is_zero_without_length_effect():
    m, _ = _estimate(make_lap_table(n_races=6), {"MEDIUM": 20, "HARD": 30})
    assert m == 0.0


def test_wear_multiplier_is_clipped():
    assert np.allclose(wear_multiplier([1, 20, 200], 0.5), [1.5, 1.0, 0.5], atol=1e-9)
    assert np.allclose(wear_multiplier([1, 20, 200], 0.0), [1.0, 1.0, 1.0])


def _tyre_time(model, facts, plan):
    ctx = make_context(model, facts, "2023-2025", "monza", n=4)
    return float(simulate(plan, ctx, model, draw_scenarios(ctx, model)).total.mean())


def test_simulator_applies_management():
    plan = Strategy(("MEDIUM", "HARD"), (40,))
    model, facts = tiny_model(resid=0.0, sc=0.0)
    plain = _tyre_time(model, facts, plan)
    model["management"] = {"2023-2025": {"m": 0.3, "ci": [0.2, 0.4]}}
    assert _tyre_time(model, facts, plan) < plain   # a 40-lap stint is driven to save tyres


def test_optimizer_plans_stay_legal_with_management():
    from strategy_engine.sim.optimizer import is_legal, optimize
    model, facts = tiny_model(resid=0.3)
    model["management"] = {"2023-2025": {"m": 0.5, "ci": [0.3, 0.7]}}
    ranked = optimize(model, facts, "2023-2025", "monza", n=200)["ranked"]
    assert ranked
    for r in ranked:
        s = Strategy(tuple(r["compounds"]), tuple(r["pit_laps"]))
        assert s.stops >= 1 and is_legal(s, facts["2023-2025"]["monza"], 50) is None


def test_model_prediction_uses_stint_length():
    from strategy_engine.eval.backtest import _model_pred
    model, facts = tiny_model(b2=0.0)
    model["management"] = {"2023-2025": {"m": 0.3, "ci": [0.2, 0.4]}}
    rows = pd.DataFrame(dict(era="2023-2025", circuit="monza", compound="MEDIUM", tire_age=[9, 9], age_first=[1, 1],
                             anchor_warm=False, stint_len=[10, 40]))
    short, long_ = _model_pred(rows, model, facts)
    assert long_ < short
