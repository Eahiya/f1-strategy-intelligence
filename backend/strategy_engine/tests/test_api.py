import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strategy_engine import pipeline
from strategy_engine.api import get_engine, router
from strategy_engine.runtime import Engine
from strategy_engine.tests.test_pipeline import clients


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    out = tmp_path_factory.mktemp("artifacts")
    pipeline.run(["ingest", "build", "fit", "pace", "passing", "backtest"], [2024], client_factory=clients(), artifact_dir=out,
                 n_boot=10)
    (out / "tracks.json").write_text('{"monza": {"points": [[0, 0], [10, 0], [10, 5]], "viewbox": [10, 5], '
                                     '"session_key": 1, "lap": 20, "driver_number": 1}}')
    engine = Engine.load(out)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_engine] = lambda: engine
    return TestClient(app)


def test_eras(client):
    r = client.get("/api/v2/eras").json()
    assert r["eras"] == ["2023-2025"] and r["default"] == "2023-2025"


def test_circuits_list(client):
    r = client.get("/api/v2/circuits", params={"era": "2023-2025"})
    assert r.status_code == 200
    ids = [c["id"] for c in r.json()]
    assert ids == sorted(ids, key=lambda i: next(c["name"] for c in r.json() if c["id"] == i))
    assert {"monza", "spa"} == set(ids)
    assert r.json()[0]["pit_loss_s"] > 0


def test_degradation_curve_has_bands(client):
    r = client.get("/api/v2/circuits/monza/degradation", params={"era": "2023-2025"}).json()
    comp = r["compounds"]["MEDIUM"]
    pt = comp["curve"][10]
    assert pt["p10"] <= pt["mean"] <= pt["p90"]
    assert {"b1", "b2", "breakpoint"} <= set(comp["params"])
    assert len(comp["points"]) <= 400 and comp["points"]


def test_degradation_says_how_far_the_data_reaches(client):
    r = client.get("/api/v2/circuits/monza/degradation", params={"era": "2023-2025"}).json()
    for comp in r["compounds"].values():
        ages = [p["age"] for p in comp["points"]]
        if comp["n_stints"]:
            assert comp["observed_to"] >= max(ages, default=0)
            assert comp["observed_to"] <= comp["curve"][-1]["age"]
        else:
            assert comp["observed_to"] is None


def test_degradation_reports_tyre_management(client):
    r = client.get("/api/v2/circuits/monza/degradation", params={"era": "2023-2025"}).json()
    m = r["management"]
    assert isinstance(m["per_10_laps"], float) and m["sentence"]


def test_optimize_returns_ranked(client):
    r = client.post("/api/v2/strategy/optimize", json={"era": "2023-2025", "circuit": "monza"})
    assert r.status_code == 200
    body = r.json()
    assert body["ranked"] and body["explanation"]
    assert body["ranked"][0]["gap_to_best"] == 0


def test_simulate_illegal_strategy_422(client):
    r = client.post("/api/v2/strategy/simulate",
                    json={"era": "2023-2025", "circuit": "monza", "compounds": ["HARD", "HARD"], "pit_laps": [20]})
    assert r.status_code == 422
    assert "two different" in r.json()["detail"]


def test_simulate_legal_strategy_ranks_vs_optimal(client):
    r = client.post("/api/v2/strategy/simulate",
                    json={"era": "2023-2025", "circuit": "monza", "compounds": ["MEDIUM", "HARD"], "pit_laps": [20]})
    assert r.status_code == 200, r.text
    assert r.json()["rank_vs_optimal"]["gap_to_best"] >= -1e-6


def test_optimize_rejects_out_of_range_overrides(client):
    for body in ({"sc_per_race": 3.5}, {"pit_loss_s": 4}, {"pit_loss_s": 61}, {"sc_per_race": -0.1}):
        r = client.post("/api/v2/strategy/optimize", json={"era": "2023-2025", "circuit": "monza", **body})
        assert r.status_code == 422, body
    ok = client.post("/api/v2/strategy/optimize",
                     json={"era": "2023-2025", "circuit": "monza", "sc_per_race": 0, "pit_loss_s": 60})
    assert ok.status_code == 200


def test_unknown_circuit_404(client):
    assert client.get("/api/v2/circuits/nowhere/degradation", params={"era": "2023-2025"}).status_code == 404
    assert client.post("/api/v2/strategy/optimize", json={"era": "2023-2025", "circuit": "nowhere"}).status_code == 404
    assert client.get("/api/v2/circuits", params={"era": "1999"}).status_code == 404


def test_unknown_race_404(client):
    assert client.get("/api/v2/races/2024/99/replay").status_code == 404


def test_races_and_replay(client):
    races = client.get("/api/v2/races", params={"era": "2023-2025"}).json()
    assert len(races) == 2
    r = client.get(f"/api/v2/races/{races[0]['season']}/{races[0]['round']}/replay").json()
    assert r["recommended"]["stops"] >= 1 and r["actual_top10"]
    assert isinstance(r["neutralised"], list)
    assert all(p["kind"] in ("SC", "VSC", "RED") and p["first"] <= p["last"] for p in r["neutralised"])


def test_report_has_metrics(client):
    r = client.get("/api/v2/model/report").json()
    assert r["dataset"]["races"] == 2
    assert "lap_delta" in r["metrics"] and r["funnel"]
    assert "per_race" not in r["metrics"]
    assert r["limitations"]


SAMPLE = {"era": "2023-2025", "circuit": "monza",
          "plans": [{"compounds": ["MEDIUM", "HARD"], "pit_laps": [20]},
                    {"compounds": ["HARD", "MEDIUM"], "pit_laps": [22]}]}


def test_sample_race_is_one_of_the_simulated_races(client):
    import numpy as np
    from strategy_engine.sim.simulator import Strategy, draw_scenarios, make_context, simulate
    engine = client.app.dependency_overrides[get_engine]()
    r = client.post("/api/v2/strategy/sample-race", json={**SAMPLE, "race": 1234})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["race"] == 1234 and body["n_races"] == 2000
    ctx = make_context(engine.model, engine.facts, "2023-2025", "monza", n=2000)
    scen = draw_scenarios(ctx, engine.model)
    for plan, out in zip(SAMPLE["plans"], body["plans"]):
        full = simulate(Strategy(tuple(plan["compounds"]), tuple(plan["pit_laps"])), ctx, engine.model, scen)
        assert out["total"] == pytest.approx(full.total[1234], abs=1e-3)
        assert len(out["lap_times"]) == body["race_laps"]
        assert sum(out["lap_times"]) == pytest.approx(out["total"], abs=0.05)


def test_sample_race_reports_safety_cars_and_pits_under_them(client):
    body = None
    for race in range(40):
        r = client.post("/api/v2/strategy/sample-race", json={**SAMPLE, "race": race, "sc_per_race": 3})
        assert r.status_code == 200, r.text
        if any(p["kind"] == "SC" for p in r.json()["track"]):
            body = r.json()
            break
    assert body, "three safety cars a race should give a safety car within 40 races"
    for p in body["track"]:
        assert p["kind"] in ("SC", "VSC") and 1 <= p["first"] <= p["last"] <= body["race_laps"]
    for plan in body["plans"]:
        assert [p["lap"] for p in plan["pits"]] == plan["pit_laps"]
        for p in plan["pits"]:
            inside = any(t["first"] <= p["lap"] <= t["last"] for t in body["track"])
            assert (p["under"] is not None) == inside


def test_sample_race_without_index_picks_one(client):
    r = client.post("/api/v2/strategy/sample-race", json=SAMPLE)
    assert r.status_code == 200, r.text
    assert 0 <= r.json()["race"] < 2000


def test_sample_race_rejects_bad_input(client):
    assert client.post("/api/v2/strategy/sample-race", json={**SAMPLE, "race": 2000}).status_code == 422
    bad = {**SAMPLE, "plans": [{"compounds": ["HARD", "HARD"], "pit_laps": [20]}]}
    assert client.post("/api/v2/strategy/sample-race", json=bad).status_code == 422
    assert client.post("/api/v2/strategy/sample-race", json={**SAMPLE, "plans": []}).status_code == 422


def test_sample_race_says_where_each_plan_planned_to_stop_and_why_it_moved(client):
    seen = set()
    for race in range(60):
        body = client.post("/api/v2/strategy/sample-race", json={**SAMPLE, "race": race, "sc_per_race": 3}).json()
        for plan, asked in zip(body["plans"], SAMPLE["plans"]):
            assert plan["planned_pit_laps"] == asked["pit_laps"]
            assert [p["lap"] for p in plan["pits"]] == plan["pit_laps"]
            for p in plan["pits"]:
                assert p["planned"] in asked["pit_laps"]
                assert (p["lap"] != p["expected"]) == (p["reason"] is not None)   # moved only with a reason
                assert p["reason"] in (None, "neutral", "wear_faster", "wear_slower")
                if p["reason"] == "neutral":
                    assert p["under"] is not None
                seen.add(p["reason"])
    assert {"neutral"} & seen, "three safety cars a race should bring some stop forward in 60 races"


def test_track_outline_is_served_for_a_circuit_that_has_one(client):
    r = client.get("/api/v2/circuits/monza/track")
    assert r.status_code == 200
    assert r.json()["points"][1] == [10, 0] and r.json()["viewbox"] == [10, 5]
    assert client.get("/api/v2/circuits/spa/track").status_code == 404


def test_pace_for_the_season_built(client):
    r = client.get("/api/v2/pace").json()
    assert r["season"] == 2024 and r["seasons"] == [2024] and r["era"] == "2023-2025"
    assert r["teams"] and all(t["lo"] <= t["gap"] <= t["hi"] for t in r["teams"])
    assert r["teams"][0]["gap"] <= r["teams"][-1]["gap"]
    assert {"forecast", "team_wear"} <= set(r["checks"])
    assert client.get("/api/v2/pace", params={"era": "2023-2025"}).json()["season"] == 2024
    assert client.get("/api/v2/pace", params={"season": 1999}).status_code == 404
    assert client.get("/api/v2/pace", params={"era": "2026"}).status_code == 404


def test_undercut_from_the_passing_model_built(client):
    c = client.get("/api/v2/circuits", params={"era": "2023-2025"}).json()[0]
    assert "pass_needs_s" in c
    body = {"era": "2023-2025", "circuit": c["id"], "lap": 15, "gap_s": 1.2, "pace_s": 0.1,
            "you": {"compound": "MEDIUM", "age": 14, "next": "HARD"},
            "them": {"compound": "MEDIUM", "age": 14, "next": "HARD"}}
    r = client.post("/api/v2/strategy/undercut", json=body)
    assert r.status_code == 200, r.text
    r = r.json()
    assert len(r["undercut"]) == 3 and len(r["overcut"]) == 3
    assert all(0 <= o["ahead_at_flag"] <= 1 for o in r["undercut"] + r["overcut"])
    bad = client.post("/api/v2/strategy/undercut", json={**body, "lap": 200})
    assert bad.status_code == 422


def test_field_race_from_the_build(client):
    c = client.get("/api/v2/circuits", params={"era": "2023-2025"}).json()[0]
    best = client.post("/api/v2/strategy/optimize", json={"era": "2023-2025", "circuit": c["id"]}).json()["ranked"][0]
    body = {"era": "2023-2025", "circuit": c["id"], "start": 8,
            "plan": {"compounds": best["compounds"], "pit_laps": best["pit_laps"]}}
    r = client.post("/api/v2/strategy/field", json=body)
    assert r.status_code == 200, r.text
    r = r.json()
    assert 1 <= r["position"]["mean"] <= r["cars"]
    assert r["traffic_loss_s"]["mean"] >= 0
    assert client.post("/api/v2/strategy/field", json={**body, "start": 0}).status_code == 422


def test_field_ranking_from_the_build(client):
    c = client.get("/api/v2/circuits", params={"era": "2023-2025"}).json()[0]
    body = {"era": "2023-2025", "circuit": c["id"], "start": 6}
    r = client.post("/api/v2/strategy/field/rank", json=body)
    assert r.status_code == 200, r.text
    ranked = r.json()["ranked"]
    assert ranked and all(1 <= x["position"]["mean"] <= r.json()["cars"] for x in ranked)
    assert client.post("/api/v2/strategy/field/rank", json={**body, "start": 0}).status_code == 422
