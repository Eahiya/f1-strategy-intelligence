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
