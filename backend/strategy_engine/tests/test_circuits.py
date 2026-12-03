import pandas as pd

from strategy_engine.data.build import build_lap_table
from strategy_engine.data.circuits import apply_grades, circuit_facts
from strategy_engine.data.ingest import RaceRef
from strategy_engine.tests.conftest import make_raw_race

ONE = ((1, "VER", "Red Bull"),)


def table(*races):
    return pd.concat([build_lap_table(ref, raw, "2023-2025") for ref, raw in races], ignore_index=True)


def ref(sk, circuit="monza", rnd=16, season=2024):
    return RaceRef(season, rnd, sk, sk, circuit, circuit.title() + " GP", "Italy", "2024-09-01")


def no_alloc():
    return pd.DataFrame(columns=["season", "round", "circuit", "hard", "medium", "soft", "source_url"])


def test_pit_loss_from_in_out_laps():
    raw = make_raw_race(drivers=ONE, deg=0.0, overrides={(1, 15): 105.0, (1, 16): 101.0})
    facts = circuit_facts(table((ref(1), raw)), no_alloc())
    assert abs(facts["2023-2025"]["monza"]["pit_loss_s"] - 42.0) < 1e-6


def test_sc_rate_per_race():
    laps = table((ref(1), make_raw_race(sc=(5, 7))),
                 (ref(2, rnd=17), make_raw_race(sc=(5, 6), vsc=(20, 21))))
    laps.loc[(laps.session_key == 2) & laps.lap.between(25, 26), "track_status"] = "SC"
    f = circuit_facts(laps, no_alloc())["2023-2025"]["monza"]
    assert f["sc_per_race"] == 1.5
    assert f["vsc_per_race"] == 0.5
    assert f["n_races"] == 2


def test_max_stint_falls_back_when_sparse():
    many = [(ref(10 + i, "spa", rnd=i), make_raw_race(stints=(("HARD", 1, 20, 0), ("MEDIUM", 21, 30, 0))))
            for i in range(4)]
    sparse = (ref(99, "monza"), make_raw_race(drivers=ONE, stints=(("HARD", 1, 12, 0), ("MEDIUM", 13, 30, 0))))
    f = circuit_facts(table(*many, sparse), no_alloc())["2023-2025"]
    assert f["spa"]["max_stint"]["HARD"] == 20
    assert f["monza"]["max_stint"]["HARD"] == 20  # only 1 completed HARD stint -> era-wide p95
    assert f["monza"]["min_stint"] >= 5


def test_grades_applied_and_missing_is_none():
    laps = table((ref(1), make_raw_race()), (ref(2, "spa", rnd=17), make_raw_race()))
    alloc = pd.DataFrame([{"season": 2024, "round": 16, "circuit": "monza", "hard": "C3", "medium": "C4",
                           "soft": "C5", "source_url": "x"}])
    g = apply_grades(laps, alloc)
    assert set(g[g.circuit == "monza"].grade) == {"C4", "C3"}
    assert g[g.circuit == "spa"].grade.isna().all()
    f = circuit_facts(g, alloc)["2023-2025"]
    assert f["monza"]["allocation"] == {"SOFT": "C5", "MEDIUM": "C4", "HARD": "C3"}
    assert f["spa"]["allocation"] is None
