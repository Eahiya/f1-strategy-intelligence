import json

import pandas as pd
import pytest

from strategy_engine import pipeline
from strategy_engine.tests.conftest import make_raw_race
from strategy_engine.tests.fakes import FakeClient, key

DRIVERS = tuple((n, f"D{n}", f"T{n // 2}") for n in range(1, 11))


def raw_for(seed):
    def stints(i):
        pit = 15 + (i * 3 + seed) % 15
        return (("MEDIUM", 1, pit, 2), ("HARD", pit + 1, 40, 0)) if i % 2 else \
               (("HARD", 1, pit, 2), ("MEDIUM", pit + 1, 40, 0))
    return make_raw_race(n_laps=40, drivers=DRIVERS, stints_fn=stints, deg=0.05, fuel=0.06,
                         sc=(30, 32) if seed else None, pit_extra=(12.0, 9.0))


def clients():
    sessions = [{"session_key": sk, "meeting_key": sk, "date_start": f"2024-0{m}-01T13:00:00+00:00",
                 "date_end": f"2024-0{m}-01T15:00:00+00:00", "circuit_short_name": c, "country_name": "X",
                 "year": 2024, "is_cancelled": False}
                for sk, m, c in ((101, 3, "Monza"), (102, 4, "Spa"))]
    o = {key("sessions", year=2024, session_name="Race"): sessions}
    for sk, seed in ((101, 0), (102, 1)):
        raw = raw_for(seed)
        for ep in ("laps", "stints", "pit", "race_control", "weather", "drivers"):
            o[key(ep, session_key=sk)] = getattr(raw, ep)
    sched = {"MRData": {"RaceTable": {"Races": [
        {"round": "1", "date": "2024-03-01", "raceName": "A GP", "url": "https://en.wikipedia.org/wiki/A_GP"},
        {"round": "2", "date": "2024-04-01", "raceName": "B GP", "url": "https://en.wikipedia.org/wiki/B_GP"}]}}}
    j = {key("2024.json"): sched}
    for r in (1, 2):
        j[key(f"2024/{r}/results.json")] = {"MRData": {"RaceTable": {"Races": [{"Results": raw_for(0).results}]}}}
    w = {key("api.php", page="A_GP"): {"parse": {"wikitext": {"*": "Pirelli brought the C1, C2 and C3 compounds."}}}}
    fakes = {"openf1": FakeClient(o), "jolpica": FakeClient(j), "wikipedia": FakeClient(w, default={})}
    return lambda name: fakes[name]


@pytest.mark.slow
def test_pipeline_end_to_end_on_fake_client(tmp_path):
    pipeline.run(["ingest", "build", "fit"], [2024], client_factory=clients(), artifact_dir=tmp_path,
                 n_boot=10)
    for f in ("laps.parquet", "circuits.json", "model.json", "funnel.json", "pirelli_allocations.csv"):
        assert (tmp_path / f).exists(), f
    model = json.loads((tmp_path / "model.json").read_text())
    assert abs(model["fuel_s_per_lap"]["2023-2025"] - 0.06) < 0.02
    laps = pd.read_parquet(tmp_path / "laps.parquet")
    assert set(laps.circuit) == {"monza", "spa"}
    assert set(laps[laps.circuit == "monza"].grade.dropna()) == {"C1", "C2"}
    circuits = json.loads((tmp_path / "circuits.json").read_text())
    assert circuits["2023-2025"]["monza"]["allocation"]["HARD"] == "C1"
