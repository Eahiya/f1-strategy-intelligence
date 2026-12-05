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
    pipeline.run(["ingest", "build", "fit", "backtest"], [2024], client_factory=clients(), artifact_dir=out,
                 n_boot=10)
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
