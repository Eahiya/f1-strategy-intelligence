"""A real race as lap-by-lap timing for every car, ready to play on the track map."""
import numpy as np
import pandas as pd
import pytest

from strategy_engine.data.trace import IncompleteTiming, race_trace

LAPS = 10


def race(drivers, status=None):
    """drivers: {code: dict(times=[...], pos=n, team=..., pits=[laps], compounds=[per lap or None])}."""
    rows = []   # laps logged without a tyre get stint 0, as OpenF1 records them
    for code, d in drivers.items():
        comps = d.get("compounds") or ["MEDIUM"] * len(d["times"])
        stint, prev = 1, None
        for i, t in enumerate(d["times"], start=1):
            if prev is not None and i - 1 in d.get("pits", []):
                stint += 1
            prev = t
            rows.append({"driver": code, "team": d.get("team", "Ferrari"), "lap": i, "lap_time": t,
                         "finish_pos": d["pos"], "pit_in": i in d.get("pits", []), "compound": comps[i - 1],
                         "stint": 0 if comps[i - 1] == "UNKNOWN" else stint, "race_laps": LAPS, "track_status": (status or {}).get(i, "GREEN")})
    return pd.DataFrame(rows)


def by_code(out):
    return {d["driver"]: d for d in out["drivers"]}


def test_complete_race_keeps_every_lap_and_orders_by_result():
    out = race_trace(race({"BBB": dict(times=[91.0] * LAPS, pos=2), "AAA": dict(times=[90.0] * LAPS, pos=1)}),
                     pit_loss_s=20)
    assert [d["driver"] for d in out["drivers"]] == ["AAA", "BBB"]
    assert out["race_laps"] == LAPS
    a = by_code(out)["AAA"]
    assert a["lap_times"] == [90.0] * LAPS and not a["retired"]


def test_a_missing_lap_mid_race_takes_the_field_median_for_that_lap():
    times = [90.0] * LAPS
    gap = times.copy()
    gap[4] = None
    out = race_trace(race({"AAA": dict(times=times, pos=1), "BBB": dict(times=[92.0] * LAPS, pos=2),
                           "CCC": dict(times=gap, pos=3)}), pit_loss_s=20)
    assert by_code(out)["CCC"]["lap_times"][4] == pytest.approx(91.0)
    assert len(by_code(out)["CCC"]["lap_times"]) == LAPS


def test_a_car_that_stops_well_short_of_the_flag_retired():
    out = race_trace(race({"AAA": dict(times=[90.0] * LAPS, pos=1), "BBB": dict(times=[90.5] * 4, pos=2)}),
                     pit_loss_s=20)
    b = by_code(out)["BBB"]
    assert b["retired"] and len(b["lap_times"]) == 4


def test_a_finisher_whose_last_lap_is_missing_still_crosses_the_line():
    out = race_trace(race({"AAA": dict(times=[90.0] * LAPS, pos=1), "BBB": dict(times=[90.5] * (LAPS - 1), pos=2)}),
                     pit_loss_s=20)
    b = by_code(out)["BBB"]
    assert not b["retired"] and len(b["lap_times"]) == LAPS
    assert sum(b["lap_times"]) > sum(by_code(out)["AAA"]["lap_times"])


def test_a_lapped_finisher_is_not_padded_or_called_retired():
    out = race_trace(race({"AAA": dict(times=[60.0] * LAPS, pos=1), "BBB": dict(times=[67.0] * (LAPS - 1), pos=2)}),
                     pit_loss_s=20)
    b = by_code(out)["BBB"]
    assert not b["retired"] and len(b["lap_times"]) == LAPS - 1


def test_red_flag_stoppage_is_cut_but_the_gaps_are_kept():
    a = [90.0] * LAPS
    b = [91.0] * LAPS
    a[4], b[4] = 1300.0, 1290.0          # the stoppage, entered at different moments
    out = race_trace(race({"AAA": dict(times=a, pos=1), "BBB": dict(times=b, pos=2)}, status={5: "RED"}),
                     pit_loss_s=20)
    ta, tb = by_code(out)["AAA"]["lap_times"], by_code(out)["BBB"]["lap_times"]
    assert max(ta[4], tb[4]) < 200
    assert np.cumsum(tb)[4] - np.cumsum(ta)[4] == pytest.approx(np.cumsum(b)[4] - np.cumsum(a)[4])
    assert out["red_flag_cut_s"] > 1000
    assert out["track"] == [{"kind": "RED", "first": 5, "last": 5}]


def test_pit_stops_and_stints_come_from_the_lap_record():
    comps = ["MEDIUM"] * 4 + ["HARD"] * 6
    times = [90.0] * LAPS
    times[4] = 112.0                     # the out-lap carries most of a stop's time
    out = race_trace(race({"AAA": dict(times=times, pos=1, pits=[4], compounds=comps, team="McLaren")}), pit_loss_s=20)
    a = by_code(out)["AAA"]
    assert a["team"] == "McLaren"
    assert a["pits"] == [{"lap": 4, "wait": 22.0}]
    assert a["stints"] == [{"compound": "MEDIUM", "first": 1, "last": 4}, {"compound": "HARD", "first": 5, "last": 10}]


def test_pit_wait_falls_back_to_the_circuit_loss_when_the_out_lap_shows_none():
    out = race_trace(race({"AAA": dict(times=[90.0] * LAPS, pos=1, pits=[4])}), pit_loss_s=21)
    assert by_code(out)["AAA"]["pits"] == [{"lap": 4, "wait": 21.0}]


def test_a_car_that_pits_and_never_comes_out_has_no_wait():
    out = race_trace(race({"AAA": dict(times=[90.0] * LAPS, pos=1), "BBB": dict(times=[91.0] * 4, pos=2, pits=[4])}),
                     pit_loss_s=21)
    assert by_code(out)["BBB"]["pits"] == []


def test_laps_logged_without_a_tyre_join_the_neighbouring_stint():
    comps = ["UNKNOWN"] + ["SOFT"] * 4 + ["HARD"] * 4 + ["UNKNOWN"]
    out = race_trace(race({"AAA": dict(times=[90.0] * LAPS, pos=1, pits=[5], compounds=comps)}), pit_loss_s=20)
    assert by_code(out)["AAA"]["stints"] == [{"compound": "SOFT", "first": 1, "last": 5},
                                             {"compound": "HARD", "first": 6, "last": 10}]


def test_the_winner_always_completes_the_distance_even_with_its_last_lap_missing():
    out = race_trace(race({"AAA": dict(times=[90.0] * (LAPS - 1), pos=1), "BBB": dict(times=[95.0] * LAPS, pos=2)}),
                     pit_loss_s=20)
    a = by_code(out)["AAA"]
    assert not a["retired"] and len(a["lap_times"]) == LAPS


def test_a_race_with_a_long_stretch_of_missing_timing_is_refused():
    holes = [90.0] * LAPS
    holes[2:7] = [None] * 5
    with pytest.raises(IncompleteTiming, match="laps 3-7"):
        race_trace(race({"AAA": dict(times=[90.0] * LAPS, pos=1), "BBB": dict(times=holes, pos=2)}), pit_loss_s=20)
