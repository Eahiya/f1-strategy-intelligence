"""The real-race replay endpoint, against the committed lap data."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strategy_engine.api import get_engine, router
from strategy_engine.config import ARTIFACT_DIR
from strategy_engine.runtime import Engine


@pytest.fixture(scope="module")
def api():
    engine = Engine.load(ARTIFACT_DIR)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_engine] = lambda: engine
    return TestClient(app)


def test_bahrain_2023_replays_with_the_real_result(api):
    r = api.get("/api/v2/races/2023/1/trace")
    assert r.status_code == 200
    t = r.json()
    assert t["circuit"] == "sakhir" and t["race_laps"] == 57
    ver, per = t["drivers"][0], t["drivers"][1]
    assert ver["driver"] == "VER" and len(ver["lap_times"]) == 57
    assert sum(per["lap_times"]) - sum(ver["lap_times"]) == pytest.approx(11.987, abs=0.5)   # official gap
    assert [p["lap"] for p in ver["pits"]] == [14, 36]
    assert {d["driver"] for d in t["drivers"] if d["retired"]} == {"OCO", "LEC", "PIA"}
    assert t["track"] == [{"kind": "VSC", "first": 41, "last": 42}]


def test_a_red_flag_stoppage_is_cut_from_the_replay(api):
    t = api.get("/api/v2/races/2023/19/trace").json()           # Mexico City 2023, stopped on lap 34
    assert t["red_flag_cut_s"] > 600
    assert max(max(d["lap_times"]) for d in t["drivers"]) < 400


def test_a_race_with_missing_timing_says_why(api):
    r = api.get("/api/v2/races/2025/6/trace")                   # Miami 2025: OpenF1 lost laps 34-56
    assert r.status_code == 404 and "missing for laps" in r.json()["detail"]


def test_an_unknown_race_is_not_found(api):
    assert api.get("/api/v2/races/2023/99/trace").status_code == 404
