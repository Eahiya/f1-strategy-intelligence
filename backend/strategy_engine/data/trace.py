"""A real race as lap-by-lap timing for every car, for playing it back on the circuit outline.

Each car's lap times sum to its real race time, so its line crossings, gaps and running order are real;
between crossings the replay moves it at that lap's average speed.
"""
import numpy as np
import pandas as pd

from strategy_engine.eval.backtest import neutralised_periods

MAX_GAP_LAPS = 3        # longer stretches of missing timing can't be filled without inventing the gaps
PIT_SHARE_MAX = 0.6     # a stop's wait, at the start of the out-lap, is at most this share of that lap


def _pit_wait(laps: list, in_lap: int, pit_loss_s: float) -> float:
    """Seconds a car stands in the pit lane at the start of its out-lap: how much slower the in- and out-laps were
    than the car's own laps either side, or the circuit's usual pit loss where that shows nothing."""
    around = [laps[i] for i in range(max(0, in_lap - 4), min(len(laps), in_lap + 4)) if i not in (in_lap - 1, in_lap)]
    excess = laps[in_lap - 1] + laps[in_lap] - 2 * float(np.median(around)) if around else 0.0
    wait = excess if excess > 2.0 else pit_loss_s
    return round(float(min(wait, PIT_SHARE_MAX * laps[in_lap])), 2)


class IncompleteTiming(ValueError):
    """The timing record has too many missing laps to replay the race faithfully."""


def _stints(d: pd.DataFrame, n_laps: int) -> list:
    """Tyre stints as lap ranges covering laps 1..n_laps. Laps OpenF1 logged without a tyre (stint 0 or
    UNKNOWN) join the neighbouring stint, as in the backtest."""
    known = d[(d.stint > 0) & (d.compound != "UNKNOWN")]
    out = []
    for _, s in known.groupby("stint", sort=True):
        out.append({"compound": str(s.compound.mode().iloc[0]), "first": int(s.lap.min()), "last": int(s.lap.max())})
    if not out:
        return []
    out[0]["first"] = 1
    for a, b in zip(out, out[1:]):
        a["last"] = b["first"] - 1
    out[-1]["last"] = n_laps
    return out


def race_trace(race: pd.DataFrame, pit_loss_s: float) -> dict:
    """Every car's lap times (gaps filled, red-flag stoppage removed), pit stops and stints, best finisher first.

    - A missing lap with later laps recorded takes the field's median for that lap.
    - A car's record that ends short of the flag means it retired, unless one more lap at its recent pace
      would take it past the leader's finish: then only its last lap is missing, and that lap is added.
    - Red-flag laps include the stoppage. The time every car spent stopped (the quickest of those laps less a
      normal lap) is cut from all of them alike, so gaps are unchanged.
    """
    race = race.sort_values(["driver", "lap"])
    R = int(race.race_laps.iloc[0])
    wide = race.pivot_table(index="driver", columns="lap", values="lap_time", aggfunc="first")
    wide = wide.reindex(columns=range(1, int(race.lap.max()) + 1))
    field = wide.median(axis=0, skipna=True)

    status = race.groupby("lap").track_status.agg(lambda s: s.value_counts().idxmax())
    green = field[status.reindex(field.index).fillna("GREEN").eq("GREEN").values]
    normal = float(green.median()) if len(green) else float(field.median())
    cut = pd.Series(0.0, index=wide.columns)
    for lap in status.index[status.eq("RED")]:
        quickest = wide[lap].min(skipna=True)
        if np.isfinite(quickest):
            cut[lap] = max(0.0, float(quickest) - normal)

    times = {}
    for drv, row in wide.iterrows():
        valid = row.dropna()
        if valid.empty:
            continue
        last = int(valid.index.max())
        run, start = 0, None
        for lap, x in row.loc[:last].items():
            run, start = (run + 1, start or lap) if pd.isna(x) else (0, None)
            if run > MAX_GAP_LAPS:
                end = next((i for i, y in row.loc[lap:last].items() if not pd.isna(y)), last + 1) - 1
                raise IncompleteTiming(f"lap timing is missing for laps {start}-{end}")
        laps = row.loc[:last].fillna(field).fillna(normal) - cut.loc[:last]
        times[drv] = [float(x) for x in laps]

    meta = race.groupby("driver").agg(team=("team", "first"), finish_pos=("finish_pos", "first"))
    # The winner covers the full distance by definition; its finish is when the flag falls for everyone.
    winner = meta.finish_pos.idxmin() if meta.finish_pos.notna().any() else min(times, key=lambda d: -len(times[d]))
    if winner in times and len(times[winner]) < R:
        w = times[winner]
        times[winner] = w + [float(np.median(w[-3:]))] * (R - len(w))
    leader_finish = sum(times[winner]) if winner in times else max(sum(t) for t in times.values())

    drivers = []
    for drv, t in times.items():
        retired = False
        if drv != winner and len(t) < R and sum(t) < leader_finish:
            pace = float(np.median(t[-3:]))
            if sum(t) + pace >= leader_finish:
                t = t + [pace]          # the record just lacks the lap on which it took the flag
            else:
                retired = True
        d = race[race.driver == drv]
        pits = [{"lap": int(p), "wait": _pit_wait(t, int(p), pit_loss_s)}
                for p in sorted(d.lap[d.pit_in.astype(bool)]) if int(p) < len(t)]
        pos = meta.finish_pos.get(drv)
        drivers.append({"driver": str(drv), "team": str(meta.team.get(drv)),
                        "finish_pos": None if pd.isna(pos) else int(pos),
                        "lap_times": [round(x, 3) for x in t], "pits": pits, "stints": _stints(d, len(t)),
                        "retired": retired})
    drivers.sort(key=lambda d: (d["finish_pos"] is None, d["finish_pos"] or 0))
    return {"race_laps": R, "track": neutralised_periods(race), "red_flag_cut_s": round(float(cut.sum()), 1),
            "drivers": drivers}
