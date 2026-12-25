import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest  # noqa: E402

from strategy_engine.data.ingest import RaceRef, RawRace  # noqa: E402


def make_raw_race(n_laps=30, drivers=((1, "VER", "Red Bull"), (4, "NOR", "McLaren"), (16, "LEC", "Ferrari")),
                  stints=(("MEDIUM", 1, 15, 0), ("HARD", 16, 30, 0)), base=82.0, deg=0.05,
                  sc=None, vsc=None, red_lap=None, rainfall=False, null_laps=(), overrides=None,
                  stints_fn=None, fuel=0.0, pit_extra=(0.0, 0.0)):
    """Build a RawRace. stints: (compound, lap_start, lap_end, tyre_age_at_start) used for every driver.
    overrides: {(driver_number, lap): lap_duration}."""
    overrides = overrides or {}
    laps, st, pit = [], [], []
    all_stints = stints
    for i, (num, _, _) in enumerate(drivers):
        stints = stints_fn(i) if stints_fn else all_stints
        for sn, (comp, a, b, age0) in enumerate(stints, start=1):
            st.append({"driver_number": num, "stint_number": sn, "lap_start": a, "lap_end": b,
                       "compound": comp, "tyre_age_at_start": age0})
            if sn > 1:
                pit.append({"driver_number": num, "lap_number": a - 1, "pit_duration": 23.0})
        for lap in range(1, n_laps + 1):
            stint = next(s for s in stints if s[1] <= lap <= s[2])
            age = stint[3] + lap - stint[1]
            dur = base + 0.3 * i + deg * age + fuel * (n_laps - lap)
            if lap == stint[2] and lap < n_laps:
                dur += pit_extra[0]
            if lap == stint[1] and lap > 1:
                dur += pit_extra[1]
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


def make_lap_table(params=None, n_races=6, seed=0, circuit="monza", era="2023-2025", race_laps=50,
                   n_drivers=12, fuel=0.06, noise=0.08, session_offset=0, season=2024, stints_override=None):
    """Clean lap table generated from known parameters.
    params: {COMPOUND: dict(offset, b1, b2, breakpoint)} applied to every race."""
    import numpy as np
    import pandas as pd
    params = params or {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.25, breakpoint=20),
                        "HARD": dict(offset=0.6, b1=0.03, b2=0.15, breakpoint=30)}
    rng = np.random.default_rng(seed)
    comps = list(params)
    rows = []
    for r in range(n_races):
        sk = session_offset + 1000 + r
        for d in range(n_drivers):
            drv_off = 80.0 + 0.15 * d
            pit = int(rng.integers(14, 36))
            seq = (comps[0], comps[-1]) if d % 2 == 0 else (comps[-1], comps[0])
            if stints_override:
                seq, pit = stints_override(d)
            bounds = [(1, pit, seq[0]), (pit + 1, race_laps, seq[1])]
            for sn, (a, b, comp) in enumerate(bounds, start=1):
                p = params[comp]
                for lap in range(a, b + 1):
                    age = lap - a + (2 if sn == 1 else 0)
                    t = (drv_off + p["offset"] + p["b1"] * age + p["b2"] * max(0, age - p["breakpoint"])
                         + fuel * (race_laps - lap) + rng.normal(0, noise))
                    rows.append(dict(season=season, round=r + 1, era=era, circuit=circuit, circuit_name=circuit,
                                     country="", session_key=sk, driver=f"D{d:02d}", team=f"T{d // 2}", lap=lap,
                                     lap_time=t, compound=comp, grade=None, stint=sn, tire_age=age,
                                     pit_in=lap == b and sn == 1, pit_out=lap == a and sn == 2,
                                     track_status="GREEN", rainfall=False, track_temp=40.0, race_laps=race_laps,
                                     finish_pos=d + 1))
    df = pd.DataFrame(rows)
    df["drop_reason"] = None
    df.loc[df.lap == 1, "drop_reason"] = "lap1"
    df.loc[df.pit_in & df.drop_reason.isna(), "drop_reason"] = "pit_in"
    df.loc[df.pit_out & df.drop_reason.isna(), "drop_reason"] = "pit_out"
    df["clean"] = df.drop_reason.isna()
    return df


def tiny_model(b1=0.05, b2=0.2, bp=20, offsets=None, resid=0.0, n_boot=10, labels=("MEDIUM", "HARD"),
               pit_loss=22.0, pit_loss_sc=11.0, sc=0.0, race_laps=50, circuit="monza", era="2023-2025",
               max_stint=None, allocation=None, fuel=0.06):
    """Hand-built (model, facts) pair for simulator/optimizer tests."""
    offsets = offsets or {"SOFT": -0.8, "MEDIUM": 0.0, "HARD": 0.6}
    b1s = b1 if isinstance(b1, dict) else {l: b1 for l in ("SOFT", "MEDIUM", "HARD")}
    params = {l: {"offset": offsets[l], "b1": b1s[l], "b2": b2, "breakpoint": bp, "weight_local": 1.0,
                  "n_stints": 50, "key": l} for l in labels}
    glob = {l: {"offset": offsets[l], "b1": b1s[l], "b2": b2, "breakpoint": bp, "n_stints": 50}
            for l in ("SOFT", "MEDIUM", "HARD")}
    model = {"fuel_s_per_lap": {era: fuel}, "global": {era: glob}, "circuits": {era: {circuit: params}},
             "residual_sd": {era: {circuit: resid}}, "base_lap": {era: {circuit: 80.0}},
             "bootstrap": {era: {circuit: {l: [[p["offset"], p["b1"], p["b2"]]] * n_boot for l, p in params.items()}}},
             "breakpoints": {era: {l: bp for l in labels}}, "sc_lap_factor": 1.4, "vsc_lap_factor": 1.3}
    facts = {era: {circuit: {"name": circuit, "country": "", "race_laps": race_laps, "n_races": 3,
                             "pit_loss_s": pit_loss, "pit_loss_sc_s": pit_loss_sc, "sc_per_race": sc,
                             "vsc_per_race": 0.0, "sc_mean_laps": 4.0, "vsc_mean_laps": 2.0,
                             "allocation": allocation,
                             "max_stint": max_stint or {"SOFT": 25, "MEDIUM": 35, "HARD": 45}, "min_stint": 5}}}
    return model, facts


# Tests run in two CI jobs: `-m "not slow"` (seconds) and `-m slow` (model fits and backtests, minutes).
# Tests that share an expensive module fixture are marked here and kept on one xdist worker, so the
# fixture is built once.
SHARED_SLOW_FIXTURES = {"client": "api-pipeline", "result": "backtest-result"}


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: fits a model or runs a backtest (minutes); CI runs these in their own job")


def pytest_collection_modifyitems(config, items):
    for item in items:
        for name, group in SHARED_SLOW_FIXTURES.items():
            if name in getattr(item, "fixturenames", ()):
                item.add_marker(pytest.mark.slow)
                item.add_marker(pytest.mark.xdist_group(group))
