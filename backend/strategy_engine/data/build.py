"""Turn a RawRace into a cleaned lap table."""
from typing import List

import numpy as np
import pandas as pd

from strategy_engine.data.ingest import RaceRef, RawRace

DROP_ORDER = ["lap1", "pit_in", "pit_out", "null_time", "track_status", "wet_compound", "wet_race", "outlier"]
WET = {"INTERMEDIATE", "WET"}
OUTLIER_FACTOR = 1.07


def _status_by_lap(race_control: list, race_laps: int) -> dict:
    status = {lap: "GREEN" for lap in range(1, race_laps + 1)}

    def window(start_msg, end_msg, label):
        start = None
        for m in sorted(race_control, key=lambda m: (m.get("lap_number") or 0)):
            msg = (m.get("message") or "").upper()
            lap = m.get("lap_number")
            if lap is None:
                continue
            if msg.startswith(start_msg):
                start = lap
            elif msg.startswith(end_msg) and start is not None:
                for l in range(start, lap + 1):
                    if status.get(l) == "GREEN":
                        status[l] = label
                start = None
        if start is not None:
            for l in range(start, race_laps + 1):
                if status.get(l) == "GREEN":
                    status[l] = label

    for m in race_control:
        if (m.get("flag") or "").upper() == "RED" and m.get("lap_number"):
            for l in (m["lap_number"], m["lap_number"] + 1):
                if l in status:
                    status[l] = "RED"
    window("SAFETY CAR DEPLOYED", "SAFETY CAR IN THIS LAP", "SC")
    window("VIRTUAL SAFETY CAR DEPLOYED", "VIRTUAL SAFETY CAR ENDING", "VSC")
    return status


def build_lap_table(ref: RaceRef, raw: RawRace, era: str) -> pd.DataFrame:
    if not raw.laps:
        return pd.DataFrame()
    drivers = {d["driver_number"]: d for d in raw.drivers}
    results = {int(r["number"]): r for r in raw.results}
    pit_laps = {(p["driver_number"], p["lap_number"]) for p in raw.pit if p.get("lap_number")}
    race_laps = max(l["lap_number"] for l in raw.laps if l.get("lap_number"))
    status = _status_by_lap(raw.race_control, race_laps)
    rainfall = any((w.get("rainfall") or 0) > 0 for w in raw.weather)
    temps = [w["track_temperature"] for w in raw.weather if w.get("track_temperature") is not None]
    track_temp = float(np.median(temps)) if temps else np.nan
    stints_by_driver = {}
    for s in raw.stints:
        stints_by_driver.setdefault(s["driver_number"], []).append(s)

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
            "pit_in": (num, lap) in pit_laps,
            "pit_out": bool(l.get("is_pit_out_lap")) or (stint is not None and stint["stint_number"] > 1
                                                         and lap == stint["lap_start"]),
            "track_status": status.get(lap, "GREEN"), "rainfall": rainfall, "track_temp": track_temp,
            "race_laps": race_laps,
            "finish_pos": int(pos) if pos and res.get("status", "Finished") else None,
        })
    df = pd.DataFrame(rows)
    df["lap_time"] = pd.to_numeric(df["lap_time"], errors="coerce")
    df["compound"] = df["compound"].str.upper()
    wet_race = rainfall or df["compound"].isin(WET).any()

    reason = pd.Series([None] * len(df), index=df.index, dtype=object)

    def mark(mask, name):
        reason[mask & reason.isna()] = name

    mark(df.lap == 1, "lap1")
    mark(df.pit_in, "pit_in")
    mark(df.pit_out, "pit_out")
    mark(df.lap_time.isna(), "null_time")
    mark(df.track_status != "GREEN", "track_status")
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
