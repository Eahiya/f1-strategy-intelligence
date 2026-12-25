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


# ---- plans react within the race -------------------------------------------------------------------------

def _no_neutral(sc):
    sc.sc[:, :] = False
    sc.vsc[:, :] = False
    return sc


def _wear_draw(model, label, b1, b2=0.2):
    """Every simulated race draws this wear for the compound, while the plan expects the fitted value."""
    model["bootstrap"]["2023-2025"]["monza"][label] = [[0.0 if label == "MEDIUM" else 0.6, b1, b2]] * 10


def test_plan_keeps_its_stops_when_wear_is_as_expected():
    model, facts = tiny_model(resid=0.3)
    ctx, sc, res = run(model, facts, S)
    assert (res.pit_laps == 20).all()


def test_faster_wear_than_expected_brings_the_stop_forward():
    model, facts = tiny_model(b1=0.05)
    _wear_draw(model, "MEDIUM", b1=0.10)
    ctx = make_context(model, facts, "2023-2025", "monza", n=20)
    res = simulate(S, ctx, model, _no_neutral(draw_scenarios(ctx, model)))
    assert (res.pit_laps[:, 0] < 20).all() and (res.pit_laps[:, 0] >= 14).all()   # within 30% of the stint


def test_slower_wear_than_expected_extends_the_stint():
    model, facts = tiny_model(b1=0.05)
    _wear_draw(model, "MEDIUM", b1=0.02)
    ctx = make_context(model, facts, "2023-2025", "monza", n=20)
    res = simulate(S, ctx, model, _no_neutral(draw_scenarios(ctx, model)))
    assert (res.pit_laps[:, 0] > 20).all() and (res.pit_laps[:, 0] <= 26).all()


def test_reacting_never_breaks_the_stint_limits():
    model, facts = tiny_model(b1=0.05, max_stint={"SOFT": 25, "MEDIUM": 35, "HARD": 32})
    _wear_draw(model, "MEDIUM", b1=0.5)             # wear ten times worse: wants to stop very early
    ctx = make_context(model, facts, "2023-2025", "monza", n=20)
    res = simulate(S, ctx, model, _no_neutral(draw_scenarios(ctx, model)))
    p = res.pit_laps[:, 0]
    assert (p >= 5).all()                           # first stint at least min_stint
    assert (50 - p <= 32).all()                     # last stint no longer than the longest hard stint seen


def test_pits_early_under_a_safety_car_shortly_before_the_stop():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0}, fuel=0.0)
    ctx = make_context(model, facts, "2023-2025", "monza", n=10)
    sc = _no_neutral(draw_scenarios(ctx, model))
    sc.sc[:, 15:18] = True                          # laps 16-18 under the safety car
    res = simulate(S, ctx, model, sc)
    assert (res.pit_laps[:, 0] == 16).all()
    assert np.allclose(res.total - 50 * 80.0 - 3 * 80.0 * 0.4, 11.0)   # safety-car pit loss, not 22 s


def test_ignores_a_safety_car_long_before_the_stop():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0}, fuel=0.0)
    ctx = make_context(model, facts, "2023-2025", "monza", n=10)
    sc = _no_neutral(draw_scenarios(ctx, model))
    sc.sc[:, 5:8] = True                            # laps 6-8: too early to stop for a lap-20 plan
    assert (simulate(S, ctx, model, sc).pit_laps[:, 0] == 20).all()


def test_fixed_plans_do_not_react():
    """Real drivers' stops are known, so replaying them must not move them."""
    model, facts = tiny_model(b1=0.05)
    _wear_draw(model, "MEDIUM", b1=0.10)
    ctx = make_context(model, facts, "2023-2025", "monza", n=10)
    sc = _no_neutral(draw_scenarios(ctx, model))
    sc.sc[:, 15:18] = True
    assert (simulate(S, ctx, model, sc, react=False).pit_laps == 20).all()


def test_two_stop_plan_reacts_at_each_stop_and_keeps_a_legal_last_stint():
    model, facts = tiny_model(b1=0.05, labels=("SOFT", "MEDIUM", "HARD"))
    _wear_draw(model, "MEDIUM", b1=0.10)
    s = Strategy(("MEDIUM", "HARD", "MEDIUM"), (15, 32))
    ctx = make_context(model, facts, "2023-2025", "monza", n=20)
    res = simulate(s, ctx, model, _no_neutral(draw_scenarios(ctx, model)))
    p = res.pit_laps
    assert (p[:, 0] < 15).all() and (np.diff(p, axis=1) >= 5).all()
    assert ((50 - p[:, 1] >= 5) & (50 - p[:, 1] <= 35)).all()


def test_a_stop_is_charged_by_where_it_falls_in_a_safety_car_or_vsc_period():
    model, facts = tiny_model(b1=0.0, b2=0.0, offsets={"SOFT": 0, "MEDIUM": 0.0, "HARD": 0.0}, pit_loss=20.0)
    facts["2023-2025"]["monza"].update(pit_loss_sc_s=16.0, pit_loss_sc_later_s=10.0,
                                       pit_loss_vsc_s=17.0, pit_loss_vsc_later_s=18.0)
    ctx = make_context(model, facts, "2023-2025", "monza", n=20, seed=0)
    sc = draw_scenarios(ctx, model)
    sc.sc[:, :], sc.vsc[:, :] = False, False
    sc.sc[:, 18:24] = True       # safety car laps 19-24
    sc.vsc[:, 34:37] = True      # VSC laps 35-37
    total = lambda lap: simulate(Strategy(("MEDIUM", "HARD"), (lap,)), ctx, model, sc, react=False).total
    green = total(10)
    assert np.allclose(green - total(19), 20.0 - 16.0)    # as the safety car comes out
    assert np.allclose(green - total(22), 20.0 - 10.0)    # with the field already slowed
    assert np.allclose(green - total(35), 20.0 - 17.0)
    assert np.allclose(green - total(36), 20.0 - 18.0)


def test_facts_without_the_later_costs_fall_back_to_the_first_lap_one():
    model, facts = tiny_model(pit_loss=20.0, pit_loss_sc=11.0)
    ctx = make_context(model, facts, "2023-2025", "monza", n=5, seed=0, pit_loss_override=30.0)
    assert (ctx.pit_loss_sc_s, ctx.pit_loss_sc_later_s, ctx.pit_loss_vsc_s, ctx.pit_loss_vsc_later_s) == \
        (16.5, 16.5, 16.5, 16.5)                           # scaled with the override, as before
