"""Turn a RawRace into a cleaned lap table."""
from typing import List

import numpy as np
import pandas as pd

from strategy_engine.data.ingest import RaceRef, RawRace

WET_RACE_SHARE = 0.10
DROP_ORDER = ["lap1", "pit_in", "pit_out", "null_time", "track_status", "restart", "wet_compound", "wet_race", "outlier"]
WET = {"INTERMEDIATE", "WET"}
OUTLIER_FACTOR = 1.07


def _is_red(m) -> bool:
    return (m.get("flag") or "").upper() == "RED" or (m.get("message") or "").upper().startswith("RED FLAG")


def _status_by_lap(race_control: list, race_laps: int) -> dict:
    status = {lap: "GREEN" for lap in range(1, race_laps + 1)}
    msgs = sorted((m for m in race_control if m.get("lap_number") is not None), key=lambda m: m["lap_number"])
    red_laps = sorted({m["lap_number"] for m in msgs if _is_red(m)})

    def window(start_msg, end_msg, label, superseded_by=()):
        # superseded_by: messages that end this window early (a VSC upgraded to a full SC).
        start_msg, end_msg = tuple(start_msg), tuple(end_msg) + tuple(superseded_by)
        # A window closes at its end message or, failing that, at the next red flag (the race is
        # suspended and restarts from a fresh state); an unclosed window runs to the flag.
        start = None

        def close(last):
            for l in range(start, last + 1):
                if status.get(l) == "GREEN":
                    status[l] = label

        for m in msgs:
            msg, lap = (m.get("message") or "").upper(), m["lap_number"]
            if msg.startswith(start_msg):
                start = lap
            elif start is not None and (msg.startswith(end_msg) or _is_red(m)):
                ends_here = msg.startswith(end_msg) and not msg.startswith(tuple(superseded_by))
                close(lap if ends_here else lap - 1)
                start = None
        if start is not None:
            close(race_laps)

    for lap in red_laps:
        for l in (lap, lap + 1):
            if l in status:
                status[l] = "RED"
    window(["SAFETY CAR DEPLOYED"], ["SAFETY CAR IN THIS LAP"], "SC")
    window(["VIRTUAL SAFETY CAR DEPLOYED", "VSC DEPLOYED"], ["VIRTUAL SAFETY CAR ENDING", "VSC ENDING"], "VSC",
           superseded_by=["SAFETY CAR DEPLOYED"])
    return status


def _merge_stints(stints: list) -> list:
    """Merge OpenF1 stint splits with no tyre change (same compound, tyre age carries on), which
    appear when cars drive through the pit lane, and renumber. Each returned stint carries
    `stop_before`: whether a real tyre change preceded it."""
    out = []
    for s in sorted(stints, key=lambda s: s.get("stint_number") or 0):
        s = dict(s)
        prev = out[-1] if out else None
        if (prev and prev.get("lap_end") is not None and s.get("lap_start") is not None
                and s.get("compound") == prev.get("compound")
                and s.get("tyre_age_at_start") == (prev.get("tyre_age_at_start") or 0)
                + prev["lap_end"] - prev["lap_start"] + 1):
            prev["lap_end"] = s.get("lap_end")
            continue
        s["stop_before"] = prev is not None
        s["stint_number"] = len(out) + 1
        out.append(s)
    return out


def build_lap_table(ref: RaceRef, raw: RawRace, era: str) -> pd.DataFrame:
    if not raw.laps:
        return pd.DataFrame()
    drivers = {d["driver_number"]: d for d in raw.drivers}
    results = {int(r["number"]): r for r in raw.results}
    pit_lane = {(p["driver_number"], p["lap_number"]) for p in raw.pit if p.get("lap_number")}
    race_laps = max(l["lap_number"] for l in raw.laps if l.get("lap_number"))
    status = _status_by_lap(raw.race_control, race_laps)
    rainfall = any((w.get("rainfall") or 0) > 0 for w in raw.weather)
    temps = [w["track_temperature"] for w in raw.weather if w.get("track_temperature") is not None]
    track_temp = float(np.median(temps)) if temps else np.nan
    stints_by_driver = {}
    for s in raw.stints:
        stints_by_driver.setdefault(s["driver_number"], []).append(s)
    stints_by_driver = {d: _merge_stints(ss) for d, ss in stints_by_driver.items()}
    # Stops come from real tyre changes in the stint data: the pit table is a lap late for some
    # circuits and also logs drive-throughs. Pit-table laps are still kept out of the clean set.
    stop_laps = {(d, ss[i - 1]["lap_end"]) for d, ss in stints_by_driver.items()
                 for i in range(1, len(ss)) if ss[i]["stop_before"] and ss[i - 1].get("lap_end")}

    rows = []
    for l in raw.laps:
        num, lap = l["driver_number"], l.get("lap_number")
        if lap is None:
            continue
        stint = next((s for s in stints_by_driver.get(num, [])
                      if s.get("lap_start") is not None and s["lap_start"] <= lap <= (s.get("lap_end") or race_laps)), None)
        drv = drivers.get(num, {})
        res = results.get(num, {})
        pos = res.get("position")
        rows.append({
            "season": ref.season, "round": ref.round, "era": era, "circuit": ref.circuit,
            "session_key": ref.session_key, "circuit_name": ref.circuit_name,
            "country": ref.country, "driver": drv.get("name_acronym") or str(num),
            "team": drv.get("team_name") or (res.get("Constructor") or {}).get("name", ""),
            "lap": lap, "lap_time": l.get("lap_duration"),
            "compound": (stint or {}).get("compound") or "UNKNOWN", "grade": None,
            "stint": (stint or {}).get("stint_number", 0),
            "tire_age": ((stint or {}).get("tyre_age_at_start") or 0) + lap - (stint or {}).get("lap_start", lap),
            "pit_in": (num, lap) in stop_laps,
            "pit_lane": (num, lap) in pit_lane,
            "pit_out": bool(l.get("is_pit_out_lap")) or (stint is not None and stint["stop_before"]
                                                         and lap == stint["lap_start"]),
            "track_status": status.get(lap, "GREEN"), "rainfall": rainfall, "track_temp": track_temp,
            "race_laps": race_laps,
            "finish_pos": int(pos) if pos and res.get("status", "Finished") else None,
            "grid": int(res["grid"]) if str(res.get("grid", "")).isdigit() else None,   # 0: pit-lane start
        })
    df = pd.DataFrame(rows)
    df["lap_time"] = pd.to_numeric(df["lap_time"], errors="coerce")
    df["compound"] = df["compound"].str.upper()
    # A race counts as wet when a meaningful share of laps ran on wet-weather tyres; a single rain
    # reading with everyone on slicks is not a wet race, and wet-tyre laps are dropped individually.
    wet_race = df["compound"].isin(WET).mean() >= WET_RACE_SHARE

    reason = pd.Series([None] * len(df), index=df.index, dtype=object)

    def mark(mask, name):
        reason[mask & reason.isna()] = name

    mark(df.lap == 1, "lap1")
    mark(df.pit_in | df.pit_lane, "pit_in")
    mark(df.pit_out, "pit_out")
    mark(df.lap_time.isna(), "null_time")
    mark(df.track_status != "GREEN", "track_status")
    # The first green lap after an SC/VSC/red flag is run on cold tyres in a bunched field.
    restart = {l for l in range(2, race_laps + 1) if status.get(l) == "GREEN" and status.get(l - 1) != "GREEN"}
    mark(df.lap.isin(restart), "restart")
    mark(df.compound.isin(WET), "wet_compound")
    if wet_race:
        mark(pd.Series(True, index=df.index), "wet_race")
    remaining = reason.isna()
    med = df[remaining].groupby(["driver", "stint"]).lap_time.transform("median")
    outlier = pd.Series(False, index=df.index)
    outlier[med.index] = df.loc[med.index, "lap_time"] > OUTLIER_FACTOR * med
    mark(outlier, "outlier")
    df["drop_reason"] = reason
    df["clean"] = reason.isna()
    return df


def cleaning_funnel(df: pd.DataFrame) -> List[dict]:
    out, remaining = [], len(df)
    for step in DROP_ORDER:
        n = int((df.drop_reason == step).sum())
        remaining -= n
        out.append({"step": step, "removed": n, "remaining": remaining})
    return out
