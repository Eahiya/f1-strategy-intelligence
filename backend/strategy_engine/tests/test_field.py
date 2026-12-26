import numpy as np
import pandas as pd
import pytest

from strategy_engine.sim.field import field_race, real_plans
from strategy_engine.sim.simulator import Strategy, make_context
from strategy_engine.sim.undercut import HELD_S, Passing
from strategy_engine.tests.conftest import tiny_model

NEVER = Passing(-30.0, 0.0, 0.0)
EASY = Passing(2.0, 4.0, 0.0)


def ctx(n=300, resid=0.1):
    model, facts = tiny_model(b1=0.08, b2=0.0, resid=resid, pit_loss=20.0, race_laps=50)
    return make_context(model, facts, "2023-2025", "monza", n=n, seed=0)


ONE = Strategy(("MEDIUM", "HARD"), (20,))


def race(c, you=ONE, you_pace=0.0, start=10, passing=NEVER, field_pace=None, plans=None):
    field_pace = np.linspace(-1.0, 1.0, 19) if field_pace is None else np.asarray(field_pace, float)
    plans = plans or [ONE] * len(field_pace)
    return field_race(c, you, you_pace, field_pace, plans, start, passing, seed=1)


def test_a_car_alone_loses_nothing_to_traffic():
    r = race(ctx(), field_pace=[], plans=[], start=1)
    assert r["traffic_loss_s"]["mean"] == pytest.approx(0.0, abs=1e-9)
    assert r["position"]["mean"] == 1.0


def test_a_fast_car_starting_at_the_back_loses_time_where_passing_is_impossible():
    c = ctx()
    stuck = race(c, you_pace=-1.5, start=20, passing=NEVER)
    free = race(c, you_pace=-1.5, start=20, passing=EASY)
    assert stuck["traffic_loss_s"]["mean"] > 20
    assert free["traffic_loss_s"]["mean"] < stuck["traffic_loss_s"]["mean"] / 2
    assert free["position"]["mean"] < stuck["position"]["mean"] - 3


def test_the_fastest_car_from_pole_has_clean_air():
    r = race(ctx(), you_pace=-1.5, start=1, passing=NEVER)
    assert r["position"]["mean"] == pytest.approx(1.0, abs=0.05)
    assert r["traffic_loss_s"]["mean"] < 1.0


def test_results_are_repeatable_and_positions_are_in_range():
    c = ctx()
    a, b = race(c), race(c)
    assert a == b
    assert 1 <= a["position"]["p10"] <= a["position"]["mean"] <= a["position"]["p90"] <= 20
    assert sum(a["position"]["share"].values()) == pytest.approx(1.0, abs=1e-6)


def test_cars_held_up_never_overlap_on_track():
    """A car that cannot pass finishes each lap at least the held-up gap behind the car ahead."""
    c = ctx(n=50)
    r = field_race(c, ONE, -1.0, np.linspace(-0.5, 0.5, 9), [ONE] * 9, 10, NEVER, seed=2, keep_times=True)
    cum = r["_cum"]                                   # (n, cars, laps) cumulative times
    order = np.sort(cum[:, :, -1], axis=1)
    assert (np.diff(order, axis=1) >= HELD_S - 1e-9).all()


def test_real_plans_reads_each_finishers_stops():
    rows = []
    for d, pit in (("A", 20), ("B", 25)):
        for lap in range(1, 51):
            rows.append(dict(era="2023-2025", circuit="monza", session_key=1, driver=d, lap=lap,
                             compound="MEDIUM" if lap <= pit else "HARD", stint=1 if lap <= pit else 2,
                             pit_in=lap == pit, race_laps=50, finish_pos=1 if d == "A" else 2, rainfall=False))
    plans = real_plans(pd.DataFrame(rows), "2023-2025", "monza")
    assert sorted(p.pit_laps for p in plans) == [(20,), (25,)]
    assert all(p.compounds == ("MEDIUM", "HARD") for p in plans)


def _engine(pace=None):
    from strategy_engine.runtime import Engine
    from strategy_engine.tests.conftest import make_lap_table
    model, facts = tiny_model(b1=0.08, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    laps = make_lap_table(n_races=1, n_drivers=10)
    passing = {"fit": None, "needs": {}, "check": {}}
    return Engine(laps, facts, {**model, "fuel_s_per_lap": {"2023-2025": 0.06}}, {}, {}, [], passing=passing,
                  pace=pace)


PACE = {"seasons": {"2024": {"era": "2023-2025", "drivers": [
    {"driver": f"D{d:02d}", "team": f"T{d // 2}", "gap": -0.5 + 0.1 * d, "races": 10} for d in range(10)]}},
    "checks": {}}


def test_engine_field_uses_the_real_plans_and_seats():
    e = _engine(PACE)
    plan = {"compounds": ["MEDIUM", "HARD"], "pit_laps": [20]}
    front = e.field("2023-2025", "monza", plan, start=1, driver="D00")
    back = e.field("2023-2025", "monza", plan, start=10, driver="D00")
    assert front["cars"] == 10 and front["driver"] == "D00"
    assert front["position"]["mean"] < back["position"]["mean"]
    assert back["traffic_loss_s"]["mean"] > front["traffic_loss_s"]["mean"]
    assert front["field"]["plans_from"]["plans"] == 10 and front["field"]["pace_from"] == 2024


def test_engine_field_without_pace_runs_an_equal_field():
    e = _engine()
    r = e.field("2023-2025", "monza", {"compounds": ["MEDIUM", "HARD"], "pit_laps": [20]}, start=5)
    assert r["cars"] == 10 and r["field"]["pace_from"] is None


def test_engine_field_rejects_a_bad_grid_slot():
    from strategy_engine.runtime import Illegal
    with pytest.raises(Illegal):
        _engine().field("2023-2025", "monza", {"compounds": ["MEDIUM", "HARD"], "pit_laps": [20]}, start=40)


def test_engine_ranks_the_quickest_plans_by_finishing_place():
    from strategy_engine.runtime import TRAFFIC_TOP
    e = _engine(PACE)
    r = e.field_ranking("2023-2025", "monza", start=5, driver="D04")
    ranked = r["ranked"]
    assert 1 <= len(ranked) <= TRAFFIC_TOP and r["cars"] == 10 and r["start"] == 5
    means = [x["position"]["mean"] for x in ranked]
    assert means == sorted(means)
    assert sorted(x["time_rank"] for x in ranked) == list(range(1, len(ranked) + 1))
    best = e.optimize("2023-2025", "monza")["ranked"][0]
    assert next(x for x in ranked if x["time_rank"] == 1)["label"] == best["label"]
    assert {"traffic_loss_s", "gap_to_best", "pit_laps", "compounds"} <= set(ranked[0])


def test_engine_ranking_rejects_a_bad_grid_slot():
    from strategy_engine.runtime import Illegal
    with pytest.raises(Illegal):
        _engine().field_ranking("2023-2025", "monza", start=40)


def _sc_scenarios(c, laps):
    from strategy_engine.sim.simulator import Scenarios
    sc = np.zeros((c.n, c.race_laps), bool)
    sc[:, [x - 1 for x in laps]] = True
    return Scenarios(param_idx=np.zeros(c.n, int), noise=np.zeros((c.n, c.race_laps)), sc=sc,
                     vsc=np.zeros_like(sc))


def test_a_safety_car_bunches_the_field():
    from strategy_engine.sim.field import SC_GAP_S
    c = ctx(n=20, resid=0.0)
    late = Strategy(("MEDIUM", "HARD"), (40,))
    r = field_race(c, late, 2.0, [0.0], [late], 2, NEVER, seed=0, keep_times=True,
                   scenarios=_sc_scenarios(c, range(20, 24)))
    cum = r["_cum"]                                           # (n, cars, laps); car 0 is you
    assert (cum[:, 0, 18] - cum[:, 1, 18] > 30).all()        # far behind before it
    gap = cum[:, 0, 22] - cum[:, 1, 22]                       # last safety-car lap (lap 23)
    assert (gap <= SC_GAP_S + 1e-9).all() and (gap >= HELD_S - 1e-9).all()


def test_a_virtual_safety_car_keeps_the_gaps():
    from strategy_engine.sim.simulator import Scenarios
    c = ctx(n=20, resid=0.0)
    late = Strategy(("MEDIUM", "HARD"), (40,))
    s = _sc_scenarios(c, range(20, 24))
    vsc = Scenarios(param_idx=s.param_idx, noise=s.noise, sc=np.zeros_like(s.sc), vsc=s.sc)
    r = field_race(c, late, 2.0, [0.0], [late], 2, NEVER, seed=0, keep_times=True, scenarios=vsc)
    assert (r["_cum"][:, 0, 22] - r["_cum"][:, 1, 22] > 30).all()


def test_traffic_ranking_prefers_the_plan_that_gets_out_of_traffic():
    """Behind a slower train where passing is impossible, stopping early to get into clean air beats a plan that
    is quicker on an empty track but stays stuck behind it."""
    from strategy_engine.sim.field import traffic_ranking
    c = ctx(n=100, resid=0.0)
    train = [Strategy(("MEDIUM", "HARD"), (30,))] * 5
    early, late = Strategy(("MEDIUM", "HARD"), (8,)), Strategy(("MEDIUM", "HARD"), (30,))
    r = traffic_ranking(c, [late, early], 0.0, [0.8] * 5, train, NEVER, start=6)
    assert [x["plan"] for x in r] == [early, late]
    assert r[0]["position"]["mean"] < r[1]["position"]["mean"]
    assert {"traffic_loss_s", "time_s"} <= set(r[0])


def test_traffic_ranking_keeps_the_time_order_on_an_empty_track():
    from strategy_engine.sim.field import traffic_ranking
    c = ctx(n=50, resid=0.0)
    a, b = Strategy(("MEDIUM", "HARD"), (25,)), Strategy(("MEDIUM", "HARD"), (10,))
    r = traffic_ranking(c, [a, b], 0.0, [], [], NEVER, start=1)
    assert r[0]["time_s"] <= r[1]["time_s"]
