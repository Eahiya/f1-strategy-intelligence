import time

import numpy as np

from strategy_engine.sim.simulator import Strategy, draw_scenarios, make_context, simulate
from strategy_engine.tests.conftest import tiny_model


def run(model, facts, strategy, n=200, seed=0, **kw):
    ctx = make_context(model, facts, "2023-2025", "monza", n=n, seed=seed, **kw)
    sc = draw_scenarios(ctx, model)
    return ctx, sc, simulate(strategy, ctx, model, sc)


S = Strategy(("MEDIUM", "HARD"), (20,))


def test_deterministic_with_seed():
    model, facts = tiny_model(resid=0.3, sc=1.0)
    a = run(model, facts, S, seed=3)[2].total
    b = run(model, facts, S, seed=3)[2].total
    assert np.array_equal(a, b)


def test_total_equals_sum_of_laps_plus_pit_loss():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0}, fuel=0.0)
    _, _, res = run(model, facts, S)
    assert np.allclose(res.total, 50 * 80.0 + 22.0)
    assert res.lap_mean.shape == (50,)


def test_sc_lowers_cost_of_stopping_under_sc():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0})
    ctx = make_context(model, facts, "2023-2025", "monza", n=50, seed=0)
    sc = draw_scenarios(ctx, model)
    sc.sc[:, :] = False
    sc.sc[:, 19] = True        # lap 20 under safety car
    on_sc = simulate(Strategy(("MEDIUM", "HARD"), (20,)), ctx, model, sc).total
    green = simulate(Strategy(("MEDIUM", "HARD"), (15,)), ctx, model, sc).total
    assert np.allclose(green - on_sc, 22.0 - 11.0)


def test_sparse_circuit_falls_back_to_pooled():
    model, facts = tiny_model(labels=("MEDIUM", "HARD"))
    _, _, res = run(model, facts, Strategy(("SOFT", "HARD"), (15,)))
    assert np.isfinite(res.total).all()


def test_pit_loss_override_applies():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0}, fuel=0.0)
    _, _, res = run(model, facts, S, pit_loss_override=40.0)
    assert np.allclose(res.total, 50 * 80.0 + 40.0)


def test_runtime_under_one_second():
    model, facts = tiny_model(resid=0.3, sc=1.0, race_laps=70)
    ctx = make_context(model, facts, "2023-2025", "monza", n=2000, seed=0)
    sc = draw_scenarios(ctx, model)
    strategies = [Strategy(("MEDIUM", "HARD"), (p,)) for p in range(15, 65)]
    t = time.perf_counter()
    for s in strategies:
        simulate(s, ctx, model, sc)
    assert time.perf_counter() - t < 1.0


def test_compound_absent_from_era_is_skipped():
    model, facts = tiny_model(labels=("MEDIUM", "HARD"))
    del model["global"]["2023-2025"]["SOFT"]
    ctx = make_context(model, facts, "2023-2025", "monza", n=10)
    assert "SOFT" not in ctx.params


def test_each_stint_pays_warmup_once():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0}, fuel=0.0)
    model["warmup_s"] = {"2023-2025": 0.5}
    _, _, res = run(model, facts, S)
    assert np.allclose(res.total, 50 * 80.0 + 22.0 + 2 * 0.5)


def test_pool_key_names_the_pool_actually_used():
    from strategy_engine.sim.simulator import pool_key
    model = {"circuits": {"e": {"x": {"MEDIUM": {"key": "C3"}}}}, "global": {"e": {"SOFT": {}, "C3": {}}}}
    fc = {"allocation": {"SOFT": "C6", "MEDIUM": "C3"}}
    assert pool_key(model, fc, "e", "x", "SOFT") == "SOFT"   # no C6 pool in the era: the label pool is used
    assert pool_key(model, fc, "e", "x", "MEDIUM") == "C3"
