import numpy as np
import pytest

from strategy_engine.sim.simulator import make_context
from strategy_engine.sim.undercut import Car, Passing, two_car
from strategy_engine.tests.conftest import tiny_model

NEVER = Passing(intercept=-30.0, slope=0.0, gap=0.0)        # nobody passes on track
EASY = Passing(intercept=0.0, slope=4.0, gap=0.0)           # a faster car gets by quickly


def ctx(**kw):
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50, **kw)
    return make_context(model, facts, "2023-2025", "monza", n=1000, seed=1)


def run(c, gap, a_pit, d_pit, passing=NEVER, a_pace=0.0, lap=20):
    attacker = Car("MEDIUM", 19, "HARD", a_pit, pace=a_pace)
    defender = Car("MEDIUM", 19, "HARD", d_pit)
    return two_car(c, attacker, defender, gap_s=gap, lap=lap, passing=passing, seed=3)


def test_pitting_first_on_worn_tyres_gains_the_place_from_close_behind():
    c = ctx()
    r = run(c, gap=0.8, a_pit=20, d_pit=21)
    assert r["ahead_after_stops"] > 0.9            # a lap on new tyres against tyres 20 laps old: ~3 s gained


def test_the_undercut_fails_from_too_far_back():
    r = run(ctx(), gap=8.0, a_pit=20, d_pit=21)
    assert r["ahead_after_stops"] < 0.05


def test_a_later_cover_gives_the_undercut_more_laps_to_work():
    c = ctx()
    one, three = (run(c, gap=4.0, a_pit=20, d_pit=d)["ahead_after_stops"] for d in (21, 23))
    assert three > one


def test_with_no_passing_the_order_after_the_stops_holds_to_the_flag():
    r = run(ctx(), gap=1.5, a_pit=20, d_pit=21, a_pace=-0.5)
    assert r["ahead_at_flag"] == pytest.approx(r["ahead_after_stops"], abs=1e-9)


def test_a_much_faster_car_gets_past_on_track_when_passing_is_easy():
    c = ctx()
    stuck = run(c, gap=8.0, a_pit=20, d_pit=21, a_pace=-0.8)
    easy = run(c, gap=8.0, a_pit=20, d_pit=21, a_pace=-0.8, passing=EASY)
    assert stuck["ahead_after_stops"] < 0.2
    assert easy["ahead_at_flag"] > stuck["ahead_at_flag"] + 0.5


def test_results_are_repeatable_and_margins_are_ordered():
    c = ctx()
    a, b = run(c, gap=2.0, a_pit=20, d_pit=21), run(c, gap=2.0, a_pit=20, d_pit=21)
    assert a == b
    m = a["margin_s"]
    assert m["p10"] <= m["p50"] <= m["p90"]


def test_stops_that_do_not_fit_the_race_are_refused():
    c = ctx()
    with pytest.raises(ValueError):
        run(c, gap=1.0, a_pit=49, d_pit=50)
    with pytest.raises(ValueError):
        run(c, gap=1.0, a_pit=19, d_pit=21)        # a stop before the current lap


# ---- the engine's undercut answer ------------------------------------------------------------------------
import pandas as pd  # noqa: E402

from strategy_engine.runtime import Engine, NotFound  # noqa: E402

PASSING = {"fit": {"intercept": {"2023-2025": -2.0}, "slope": 2.0, "gap": -4.0,
                   "circuits": {"2023-2025": {"monza": {"intercept": -1.0, "close_laps": 500, "passes": 60}}}},
           "needs": {"2023-2025": {"monza": 0.2}}, "check": {}}


def engine():
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    return Engine(pd.DataFrame(), facts, {**model, "fuel_s_per_lap": {"2023-2025": 0.06}}, {}, {}, [],
                  passing=PASSING)


def body(**kw):
    return dict(era="2023-2025", circuit="monza", lap=20, gap_s=1.5,
                you={"compound": "MEDIUM", "age": 19, "next": "HARD"},
                them={"compound": "MEDIUM", "age": 19, "next": "HARD"}, pace_s=0.0) | kw


def test_undercut_answers_each_cover_lap_and_the_overcut():
    r = engine().undercut(**body())
    assert [o["cover_laps"] for o in r["undercut"]] == [1, 2, 3]
    assert [o["cover_laps"] for o in r["overcut"]] == [1, 2, 3]
    u = [o["ahead_after_stops"] for o in r["undercut"]]
    assert u[0] <= u[1] <= u[2]                     # the longer they wait, the more the new tyres gain
    assert r["needs_s"] == 0.2 and r["passing"]["close_laps"] == 500


def test_being_quicker_helps_both_ways():
    e = engine()
    slow, quick = e.undercut(**body(pace_s=-0.3)), e.undercut(**body(pace_s=0.3))
    assert quick["undercut"][0]["ahead_at_flag"] > slow["undercut"][0]["ahead_at_flag"]


def test_undercut_refuses_what_cannot_be_raced():
    e = engine()
    with pytest.raises(NotFound):
        e.undercut(**body(circuit="nowhere"))
    with pytest.raises(ValueError):
        e.undercut(**body(lap=48))                  # no room for both stops before the flag
    with pytest.raises(ValueError):
        e.undercut(**body(you={"compound": "INTERMEDIATE", "age": 5, "next": "HARD"}))   # dry tyres only


def test_engine_prefers_the_held_out_undercut_check_from_the_backtest():
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    strict = {"n": 9, "held_out": True}
    e = Engine(pd.DataFrame(), facts, {**model, "fuel_s_per_lap": {"2023-2025": 0.06}},
               {"undercut_check": strict}, {}, [], passing={**PASSING, "check": {"undercuts": {"n": 50}}})
    car = {"compound": "MEDIUM", "age": 14, "next": "HARD"}
    r = e.undercut("2023-2025", "monza", 15, 1.5, car, car)
    assert r["check"]["undercuts"] == strict


def test_the_measured_correction_moves_the_undercut_by_cover_lap():
    from strategy_engine.sim.undercut import UndercutCorrection
    c = ctx()
    a, d = Car("MEDIUM", 19, "HARD", 20), Car("MEDIUM", 19, "HARD", 21)
    plain = two_car(c, a, d, gap_s=2.0, lap=20, passing=NEVER, seed=3)["ahead_after_stops"]
    costly = two_car(c, a, d, gap_s=2.0, lap=20, passing=NEVER, seed=3,
                     correction=UndercutCorrection(at_stop_s=3.0, per_lap_s=0.0))["ahead_after_stops"]
    assert costly < plain - 0.3
    late = Car("MEDIUM", 19, "HARD", 23)
    gain = UndercutCorrection(at_stop_s=0.0, per_lap_s=-2.0)
    assert (two_car(c, a, late, gap_s=8.0, lap=20, passing=NEVER, seed=3, correction=gain)["ahead_after_stops"]
            > two_car(c, a, late, gap_s=8.0, lap=20, passing=NEVER, seed=3)["ahead_after_stops"] + 0.3)


def test_the_correction_leaves_the_overcut_alone():
    from strategy_engine.sim.undercut import UndercutCorrection
    c = ctx()
    a, d = Car("MEDIUM", 19, "HARD", 22), Car("MEDIUM", 19, "HARD", 20)
    corr = UndercutCorrection(at_stop_s=3.0, per_lap_s=-1.0)
    assert (two_car(c, a, d, 1.0, 20, NEVER, seed=3, correction=corr)
            == two_car(c, a, d, 1.0, 20, NEVER, seed=3))


def test_engine_applies_the_measured_undercut_correction():
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    corr = {"at_stop_s": 4.0, "per_lap_s": 0.0, "n": 150}
    e = Engine(pd.DataFrame(), facts, {**model, "fuel_s_per_lap": {"2023-2025": 0.06}}, {}, {}, [],
               passing={**PASSING, "undercut_correction": corr})
    plain, corrected = engine().undercut(**body()), e.undercut(**body())
    assert corrected["undercut"][0]["ahead_after_stops"] < plain["undercut"][0]["ahead_after_stops"] - 0.2
    assert corrected["overcut"] == plain["overcut"]
    assert corrected["correction"] == corr and plain["correction"] is None
