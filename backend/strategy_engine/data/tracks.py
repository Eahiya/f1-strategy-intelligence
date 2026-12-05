"""Circuit outlines for the track map, traced from one clean racing lap of real car positions (OpenF1 /location).

One lap per circuit, from its latest race in the lap table: the car's x/y positions over a green, clean lap,
resampled evenly along the lap and scaled into an SVG box. The first point is where the lap starts, the
timing line."""
from datetime import datetime, timedelta
from typing import Dict, List

import numpy as np
import pandas as pd


def outline_from_locations(locs: List[dict], n: int = 300, size: float = 1000.0) -> dict:
    """locs: [{x, y}] in lap order. Returns {points: [[x, y]] * n, viewbox: [w, h]} with the longer side `size`,
    north up (SVG y grows downwards), evenly spaced along the lap, starting where the lap starts."""
    xy = np.asarray([[p["x"], p["y"]] for p in locs], float)
    keep = np.r_[True, np.any(np.diff(xy, axis=0) != 0, axis=1)]
    xy = xy[keep]
    seg = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    s = np.r_[0.0, np.cumsum(seg)]
    target = np.linspace(0.0, s[-1], n)
    pts = np.column_stack([np.interp(target, s, xy[:, 0]), np.interp(target, s, xy[:, 1])])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    span = hi - lo
    scale = size / max(span.max(), 1e-9)
    w, h = span * scale
    out = np.column_stack([(pts[:, 0] - lo[0]) * scale, (hi[1] - pts[:, 1]) * scale])
    return {"points": np.round(out, 1).tolist(), "viewbox": [round(float(w), 1), round(float(h), 1)]}


def _clean_lap(race: pd.DataFrame) -> int:
    """A lap number most of the field ran clean under green: the median such lap."""
    ok = race[race.clean & race.track_status.eq("GREEN")]
    if ok.empty:
        raise ValueError("no clean green lap")
    counts = ok.groupby("lap").size()
    best = counts[counts >= counts.max() * 0.8].index
    return int(np.median(best))


def fetch_outline(openf1, session_key: int, lap_number: int) -> dict:
    laps = [l for l in openf1.get_json("laps", {"session_key": session_key, "lap_number": lap_number})
            if l.get("lap_duration") and not l.get("is_pit_out_lap")]
    if not laps:
        raise ValueError(f"no timed lap {lap_number} in session {session_key}")
    lap = min(laps, key=lambda l: l["lap_duration"])
    start = datetime.fromisoformat(lap["date_start"])
    end = start + timedelta(seconds=float(lap["lap_duration"]))
    fmt = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
    locs = openf1.get_json("location", {"session_key": session_key, "driver_number": lap["driver_number"],
                                        "date>": fmt(start), "date<": fmt(end)})
    if len(locs) < 50:
        raise ValueError(f"only {len(locs)} positions for lap {lap_number} in session {session_key}")
    return {**outline_from_locations(locs), "session_key": int(session_key), "lap": int(lap_number),
            "driver_number": int(lap["driver_number"])}


def build_tracks(openf1, laps: pd.DataFrame) -> Dict[str, dict]:
    """{circuit: outline} from each circuit's latest race. A circuit whose positions can't be fetched is left
    out (the app then shows no map for it)."""
    out = {}
    for circuit, race_laps in laps.groupby("circuit"):
        errors = []
        for sk in sorted(race_laps.session_key.unique(), reverse=True):    # latest race first
            try:
                out[circuit] = fetch_outline(openf1, int(sk), _clean_lap(race_laps[race_laps.session_key == sk]))
                break
            except (ValueError, KeyError) as e:
                errors.append(f"{sk}: {e}")
        if circuit not in out:
            print(f"[tracks] {circuit}: skipped ({'; '.join(errors)})", flush=True)
    return out
