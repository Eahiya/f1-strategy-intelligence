import math

import numpy as np
import pandas as pd

from strategy_engine.data.tracks import build_tracks, outline_from_locations


def _ellipse(n=400, a=4000, b=1000, cx=-200, cy=300):
    return [{"x": cx + a * math.cos(2 * math.pi * i / n), "y": cy + b * math.sin(2 * math.pi * i / n)} for i in range(n)]


def test_outline_is_resampled_evenly_and_fits_the_box():
    pts = _ellipse()
    pts.insert(5, dict(pts[4]))                     # the feed repeats positions when a car is slow
    out = outline_from_locations(pts, n=200, size=1000)
    xy = np.asarray(out["points"])
    assert xy.shape == (200, 2)
    w, h = out["viewbox"]
    assert w == 1000 and 240 <= h <= 260            # 4:1 ellipse keeps its shape
    assert xy[:, 0].min() >= 0 and xy[:, 0].max() <= w and xy[:, 1].min() >= 0 and xy[:, 1].max() <= h
    steps = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    assert steps.max() / steps.min() < 1.2          # even spacing along the lap


def test_outline_starts_at_the_line_and_draws_north_up():
    pts = _ellipse()
    out = outline_from_locations(pts, n=100, size=1000)
    first = out["points"][0]
    assert first[0] > 990                            # the lap starts at the right-hand end, where the car was
    quarter = out["points"][25]                      # a quarter lap later the car is at the top (y up in the data)
    assert quarter[1] < 10                           # SVG y grows downwards, so north is near 0


def test_build_tracks_uses_a_clean_green_lap_of_each_circuits_latest_race():
    class Fake:
        def __init__(self):
            self.calls = []

        def get_json(self, path, params):
            self.calls.append((path, params))
            if path == "laps":
                return [{"driver_number": 1, "date_start": "2024-03-02T15:34:47.658000+00:00", "lap_duration": 95.2,
                         "is_pit_out_lap": False},
                        {"driver_number": 11, "date_start": "2024-03-02T15:34:49.000000+00:00", "lap_duration": None,
                         "is_pit_out_lap": False}]
            if path == "location":
                return [{**p, "date": "x"} for p in _ellipse(300)]
            raise AssertionError(path)

    laps = pd.DataFrame([
        dict(circuit="sakhir", session_key=9000, lap=l, clean=True, track_status="GREEN") for l in range(2, 40)
    ] + [dict(circuit="sakhir", session_key=9472, lap=l, clean=l != 20, track_status="SC" if l < 6 else "GREEN")
         for l in range(1, 50)])
    fake = Fake()
    tracks = build_tracks(fake, laps)
    assert set(tracks) == {"sakhir"}
    laps_call = [p for path, p in fake.calls if path == "laps"][0]
    assert laps_call["session_key"] == 9472 and laps_call["lap_number"] != 20
    loc = [p for path, p in fake.calls if path == "location"][0]
    assert loc["driver_number"] == 1 and loc["date>"].startswith("2024-03-02T15:34:47")
    assert tracks["sakhir"]["session_key"] == 9472 and len(tracks["sakhir"]["points"]) > 100


def test_build_tracks_falls_back_to_an_earlier_race_when_the_latest_has_no_usable_lap():
    class Fake:
        def get_json(self, path, params):
            if path == "laps":
                return [{"driver_number": 1, "date_start": "2024-03-02T15:34:47.658000+00:00", "lap_duration": 95.2,
                         "is_pit_out_lap": False}]
            if path == "location":
                return [] if params["session_key"] == 2 else _ellipse(300)
            raise AssertionError(path)

    laps = pd.DataFrame([dict(circuit="x", session_key=3, lap=l, clean=False, track_status="GREEN") for l in range(1, 30)]
                        + [dict(circuit="x", session_key=2, lap=l, clean=True, track_status="GREEN") for l in range(1, 30)]
                        + [dict(circuit="x", session_key=1, lap=l, clean=True, track_status="GREEN") for l in range(1, 30)])
    tracks = build_tracks(Fake(), laps)
    assert tracks["x"]["session_key"] == 1       # 3 has no clean lap, 2 has no positions
