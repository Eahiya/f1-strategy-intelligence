import numpy as np
import pandas as pd

from strategy_engine.model.start import estimate_start_cost
from strategy_engine.sim.simulator import Strategy, draw_scenarios, make_context, simulate
from strategy_engine.tests.conftest import tiny_model


def _starts(hard_cost=0.5, n_races=30, seed=0, era="2023-2025"):
    rng = np.random.default_rng(seed)
    rows = []
    for sk in range(n_races):
        for g in range(1, 21):
            comp = "HARD" if g > 14 and rng.random() < 0.6 else ("SOFT" if rng.random() < 0.2 else "MEDIUM")
            t = 100 + 0.6 * g + (hard_cost if comp == "HARD" else 0.0) + rng.normal(0, 0.8)
            rows.append(dict(session_key=sk, era=era, driver=f"D{g}", lap=1, lap_time=t, compound=comp, grid=g,
                             rainfall=False))
    return pd.DataFrame(rows)


def test_start_cost_is_measured_against_medium_starters_from_the_same_grid_slots():
    est = estimate_start_cost(_starts(0.5))
    assert abs(est["2023-2025"]["HARD"]["s"] - 0.5) < 0.2
    assert abs(est["2023-2025"]["SOFT"]["s"]) < 0.2
    assert est["2023-2025"]["HARD"]["se"] > 0


def test_start_cost_leaves_out_a_race_and_pit_lane_starts():
    d = _starts(0.5)
    d.loc[d.session_key == 0, "lap_time"] += np.where(d.compound[d.session_key == 0] == "HARD", 50.0, 0.0)
    d.loc[d.grid == 20, "grid"] = 0
    a = estimate_start_cost(d, exclude_session=0)
    assert abs(a["2023-2025"]["HARD"]["s"] - 0.5) < 0.2


def test_simulator_charges_the_start_tyre_on_lap_one():
    model, facts = tiny_model(b1=0.05, b2=0.0, resid=0.0)
    hm, mh = Strategy(("HARD", "MEDIUM"), (25,)), Strategy(("MEDIUM", "HARD"), (25,))
    ctx = make_context(model, facts, "2023-2025", "monza", n=4)
    base = {s: float(simulate(s, ctx, model, draw_scenarios(ctx, model)).total.mean()) for s in (hm, mh)}
    model["start_s"] = {"2023-2025": {"HARD": 1.0}}
    ctx = make_context(model, facts, "2023-2025", "monza", n=4)
    after = {s: float(simulate(s, ctx, model, draw_scenarios(ctx, model)).total.mean()) for s in (hm, mh)}
    assert abs(after[hm] - base[hm] - 1.0) < 1e-6 and abs(after[mh] - base[mh]) < 1e-6


def test_optimizer_screening_includes_the_start_cost():
    from strategy_engine.sim.optimizer import _det_score, _stint_cost_tables
    model, facts = tiny_model(b1=0.05, b2=0.0, resid=0.0)
    model["start_s"] = {"2023-2025": {"HARD": 1.0}}
    ctx = make_context(model, facts, "2023-2025", "monza", n=4)
    t = _stint_cost_tables(ctx, 50)
    hm, mh = Strategy(("HARD", "MEDIUM"), (25,)), Strategy(("MEDIUM", "HARD"), (25,))
    plain = _det_score(hm, t, 20.0, 50) - _det_score(mh, t, 20.0, 50)
    assert abs(_det_score(hm, t, 20.0, 50, ctx.start_s) - _det_score(mh, t, 20.0, 50, ctx.start_s) - plain - 1.0) < 1e-9
