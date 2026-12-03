import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest  # noqa: E402

from strategy_engine.data.ingest import RaceRef, RawRace  # noqa: E402


def make_raw_race(n_laps=30, drivers=((1, "VER", "Red Bull"), (4, "NOR", "McLaren"), (16, "LEC", "Ferrari")),
                  stints=(("MEDIUM", 1, 15, 0), ("HARD", 16, 30, 0)), base=82.0, deg=0.05,
                  sc=None, vsc=None, red_lap=None, rainfall=False, null_laps=(), overrides=None):
    """Build a RawRace. stints: (compound, lap_start, lap_end, tyre_age_at_start) used for every driver.
    overrides: {(driver_number, lap): lap_duration}."""
    overrides = overrides or {}
    laps, st, pit = [], [], []
    for i, (num, _, _) in enumerate(drivers):
        for sn, (comp, a, b, age0) in enumerate(stints, start=1):
            st.append({"driver_number": num, "stint_number": sn, "lap_start": a, "lap_end": b,
                       "compound": comp, "tyre_age_at_start": age0})
            if sn > 1:
                pit.append({"driver_number": num, "lap_number": a - 1, "pit_duration": 23.0})
        for lap in range(1, n_laps + 1):
            stint = next(s for s in stints if s[1] <= lap <= s[2])
            age = stint[3] + lap - stint[1]
            dur = base + 0.3 * i + deg * age
            dur = overrides.get((num, lap), dur)
            if (num, lap) in null_laps:
                dur = None
            laps.append({"driver_number": num, "lap_number": lap, "lap_duration": dur,
                         "is_pit_out_lap": lap == stint[1] and lap > 1})
    rc = []
    if sc:
        rc += [{"lap_number": sc[0], "category": "SafetyCar", "flag": None, "message": "SAFETY CAR DEPLOYED"},
               {"lap_number": sc[1], "category": "SafetyCar", "flag": None, "message": "SAFETY CAR IN THIS LAP"}]
    if vsc:
        rc += [{"lap_number": vsc[0], "category": "SafetyCar", "flag": None, "message": "VIRTUAL SAFETY CAR DEPLOYED"},
               {"lap_number": vsc[1], "category": "SafetyCar", "flag": None, "message": "VIRTUAL SAFETY CAR ENDING"}]
    if red_lap:
        rc.append({"lap_number": red_lap, "category": "Flag", "flag": "RED", "message": "RED FLAG"})
    weather = [{"rainfall": 1 if rainfall else 0, "track_temperature": 40.0, "air_temperature": 25.0}] * 3
    drv = [{"driver_number": n, "name_acronym": a, "team_name": t} for n, a, t in drivers]
    results = [{"number": str(n), "position": str(p), "status": "Finished",
                "Driver": {"code": a}, "Constructor": {"name": t}}
               for p, (n, a, t) in enumerate(drivers, start=1)]
    return RawRace(laps=laps, stints=st, pit=pit, race_control=rc, weather=weather, drivers=drv, results=results)


REF = RaceRef(2024, 16, 9590, 1244, "monza", "Italian Grand Prix", "Italy", "2024-09-01")


@pytest.fixture
def raw_race_factory():
    return make_raw_race
