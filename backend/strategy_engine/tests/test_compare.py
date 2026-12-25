"""Head-to-head comparison of two plans on the same simulated races, against the committed model."""
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strategy_engine.api import get_engine, router
from strategy_engine.config import ARTIFACT_DIR
from strategy_engine.runtime import Engine
from strategy_engine.sim.simulator import Strategy, draw_scenarios, make_context, simulate

ERA, CIRCUIT = "2023-2025", "miami"   # Miami has safety cars, so both splits are filled
ONE_STOP = {"compounds": ["MEDIUM", "HARD"], "pit_laps": [22]}
TWO_STOP = {"compounds": ["MEDIUM", "HARD", "MEDIUM"], "pit_laps": [17, 36]}


@pytest.fixture(scope="module")
def engine():
    return Engine.load(ARTIFACT_DIR)


@pytest.fixture(scope="module")
def api(engine):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_engine] = lambda: engine
    return TestClient(app)


def compare(api, plans, circuit=CIRCUIT, **kw):
    return api.post("/api/v2/strategy/compare", json={"era": ERA, "circuit": circuit, "plans": plans, **kw})


def totals(engine, plan, circuit=CIRCUIT, **kw):
    ctx = make_context(engine.model, engine.facts, ERA, circuit, n=2000, **kw)
    scen = draw_scenarios(ctx, engine.model)
    res = simulate(Strategy(tuple(plan["compounds"]), tuple(plan["pit_laps"])), ctx, engine.model, scen)
    return res.total, (scen.sc | scen.vsc).any(axis=1)


def test_compare_scores_both_plans_on_the_same_races(api, engine):
    r = compare(api, [ONE_STOP, TWO_STOP])
    assert r.status_code == 200, r.text
    d = r.json()
    a, neutral = totals(engine, ONE_STOP)
    b, _ = totals(engine, TWO_STOP)
    assert d["n_races"] == 2000
    assert [p["label"] for p in d["plans"]] == ["M-H", "M-H-M"]
    assert d["a_ahead"] == pytest.approx(float((a < b).mean()), abs=1e-4)
    margin = b - a
    assert d["margin"]["median"] == pytest.approx(float(np.median(margin)), abs=1e-2)
    assert d["margin"]["p10"] <= d["margin"]["median"] <= d["margin"]["p90"]
    assert d["neutralised"]["races"] == int(neutral.sum())
    assert d["neutralised"]["a_ahead"] == pytest.approx(float((a < b)[neutral].mean()), abs=1e-4)
    assert d["green"]["races"] + d["neutralised"]["races"] == 2000


def test_swapping_the_plans_mirrors_the_result(api):
    ab = compare(api, [ONE_STOP, TWO_STOP]).json()
    ba = compare(api, [TWO_STOP, ONE_STOP]).json()
    assert ab["a_ahead"] + ba["a_ahead"] == pytest.approx(1, abs=1e-3)
    assert ab["margin"]["median"] == pytest.approx(-ba["margin"]["median"], abs=1e-2)


def test_histogram_covers_every_race_and_is_ordered(api):
    h = compare(api, [ONE_STOP, TWO_STOP]).json()["histogram"]
    assert sum(h["counts"]) == 2000
    assert len(h["edges"]) == len(h["counts"]) + 1
    assert h["edges"] == sorted(h["edges"])


def test_a_circuit_without_safety_cars_has_an_empty_neutralised_split(api, engine):
    d = compare(api, [ONE_STOP, TWO_STOP], circuit="monza").json()
    _, neutral = totals(engine, ONE_STOP, circuit="monza")
    assert not neutral.any()
    assert d["neutralised"] == {"races": 0, "a_ahead": None}
    assert d["green"]["a_ahead"] == d["a_ahead"]


def test_what_if_overrides_reach_the_comparison(api, engine):
    d = compare(api, [ONE_STOP, TWO_STOP], circuit="monza", sc_per_race=3).json()
    _, neutral = totals(engine, ONE_STOP, circuit="monza", sc_override=3)
    assert neutral.any()
    assert d["neutralised"]["races"] == int(neutral.sum())


@pytest.mark.parametrize("plans", [[ONE_STOP], [ONE_STOP, TWO_STOP, ONE_STOP], [ONE_STOP, dict(ONE_STOP)],
                                   [ONE_STOP, {"compounds": ["HARD", "HARD"], "pit_laps": [20]}]])
def test_compare_rejects_anything_but_two_different_legal_plans(api, plans):
    assert compare(api, plans).status_code == 422
