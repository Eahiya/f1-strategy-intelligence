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


def test_sc_pit_loss_is_green_loss_times_pooled_sc_ratio():
    two = ((1, "VER", "Red Bull"), (4, "NOR", "McLaren"))
    one_stop = lambda i: (("MEDIUM", 1, 15, 0), ("HARD", 16, 30, 0)) if i == 0 else (("MEDIUM", 1, 30, 0),)
    green = lambda extra: make_raw_race(drivers=ONE, deg=0.0, overrides={(1, 15): 82 + extra, (1, 16): 82 + extra})
    # Under SC the field laps at 110 s and VER loses 12 s against it.
    over = {(n, l): 110.0 for n in (1, 4) for l in (15, 16)}
    over[(1, 15)], over[(1, 16)] = 116.0, 116.0
    sc_race = make_raw_race(drivers=two, deg=0.0, sc=(14, 17), overrides=over, stints_fn=one_stop)
    laps = pd.concat([table((ref(1), green(10)), (ref(2, rnd=2), green(10)), (ref(3, "spa", rnd=3), green(15))),
                      build_lap_table(ref(4, "spa", rnd=4, season=2026), sc_race, "2026")], ignore_index=True)
    f = circuit_facts(laps, no_alloc())["2023-2025"]
    # ratio pooled across eras = median SC loss 12 / median green loss 20 = 0.6
    assert abs(f["monza"]["pit_loss_sc_s"] - 12.0) < 1e-6
    assert abs(f["spa"]["pit_loss_sc_s"] - 18.0) < 1e-6


def test_red_flag_stops_ignored_for_pit_loss():
    raw = make_raw_race(drivers=ONE, deg=0.0, red_lap=15, overrides={(1, 15): 105.0, (1, 16): 2000.0})
    other = make_raw_race(drivers=ONE, deg=0.0, overrides={(1, 15): 105.0, (1, 16): 101.0})
    facts = circuit_facts(table((ref(1), raw), (ref(2, rnd=17), other)), no_alloc())
    assert abs(facts["2023-2025"]["monza"]["pit_loss_s"] - 42.0) < 1e-6


def test_stint_containing_red_flag_change_is_not_a_completed_stint():
    # Red-flag tyre change on lap 1 is recorded as a pit, but the stint then runs to the flag.
    many = [(ref(10 + i, "spa", rnd=i), make_raw_race(stints=(("HARD", 1, 20, 0), ("MEDIUM", 21, 30, 0))))
            for i in range(4)]
    laps = table(*many)
    laps.loc[(laps.session_key == 10) & (laps.lap == 1), "pit_in"] = True
    laps.loc[(laps.session_key == 10) & (laps.stint == 2), "stint"] = 1
    from strategy_engine.data.circuits import _completed_stints
    done = _completed_stints(laps)
    assert not ((done.session_key == 10) & (done.length == 30)).any()


def test_stop_with_out_lap_under_sc_is_not_a_green_stop():
    # Lapped car: SC is logged on the leader's lap 16, but this car's in-lap 15 is already slow.
    green = make_raw_race(drivers=ONE, deg=0.0, overrides={(1, 15): 105.0, (1, 16): 101.0})
    two = ((1, "VER", "Red Bull"), (4, "NOR", "McLaren"))
    late_sc = make_raw_race(drivers=two, deg=0.0, sc=(16, 18), overrides={(1, 15): 100.0, (1, 16): 110.0},
                            stints_fn=lambda i: (("MEDIUM", 1, 15, 0), ("HARD", 16, 30, 0)) if i == 0
                            else (("MEDIUM", 1, 30, 0),))
    facts = circuit_facts(table((ref(1), green), (ref(2, rnd=17), late_sc)), no_alloc())
    assert abs(facts["2023-2025"]["monza"]["pit_loss_s"] - 42.0) < 1e-6


def test_stint_ended_by_red_flag_is_not_a_completed_stint():
    many = [(ref(10 + i, "spa", rnd=i), make_raw_race(stints=(("HARD", 1, 20, 0), ("MEDIUM", 21, 30, 0))))
            for i in range(4)]
    red = (ref(20, "spa", rnd=9), make_raw_race(stints=(("HARD", 1, 2, 0), ("MEDIUM", 3, 30, 0)), red_lap=3))
    f = circuit_facts(table(*many, red), no_alloc())["2023-2025"]["spa"]
    assert f["max_stint"]["HARD"] == 20 and f["min_stint"] >= 5
    from strategy_engine.data.circuits import _completed_stints
    lengths = _completed_stints(table(*many, red)).query("compound == 'HARD'").length
    assert (lengths == 20).all() and len(lengths) == 12  # 4 races x 3 drivers; the red-flag stint is out


def test_max_stint_counts_final_stints():
    races = [(ref(10 + i, "spa", rnd=i), make_raw_race(stints=(("MEDIUM", 1, 10, 0), ("HARD", 11, 30, 0))))
             for i in range(4)]
    f = circuit_facts(table(*races), no_alloc())["2023-2025"]["spa"]
    assert f["max_stint"]["HARD"] == 20
