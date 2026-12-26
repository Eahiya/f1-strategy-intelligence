"""What the start costs on each tyre: lap-1 time against medium starters from the same grid slots.

Lap 1 is dropped from the tyre fits (standing start, the field packed together), so the tyre model cannot see that
cold hard tyres lose time off the line. Per era, lap-1 times of dry races are regressed on the race (one intercept
each), the grid slot (each slot further back loses time in the pack) and the starting compound, against medium.
Pit-lane starts (grid 0) and lap-1 times more than OUTLIER_S from the race median (incidents) are left out.
"""
from typing import Optional

import numpy as np
import pandas as pd

OUTLIER_S = 15.0
COMPOUNDS = ("SOFT", "HARD")
MIN_STARTERS = 10      # fewer starters on a compound than this: no estimate for it


def estimate_start_cost(laps: pd.DataFrame, exclude_session: Optional[int] = None) -> dict:
    """{era: {compound: {"s": seconds against medium, "se": standard error, "n": starters}}}."""
    if "grid" not in laps:
        return {}
    d = laps[(laps.lap == 1) & laps.grid.notna() & (laps.grid > 0) & laps.lap_time.notna()]
    if "rainfall" in d:
        wet = laps.groupby("session_key").rainfall.transform("any").astype(bool)
        d = d[~wet.loc[d.index]]
    if exclude_session is not None:
        d = d[d.session_key != exclude_session]
    d = d[d.compound.isin(("MEDIUM",) + COMPOUNDS)]
    out = {}
    for era, e in d.groupby("era"):
        rel = e.lap_time - e.groupby("session_key").lap_time.transform("median")
        e = e[rel.abs() < OUTLIER_S]
        comps = [c for c in COMPOUNDS if (e.compound == c).sum() >= MIN_STARTERS]
        if not comps or e.session_key.nunique() < 3:
            continue
        races = pd.get_dummies(e.session_key.astype(str)).astype(float).to_numpy()
        X = np.column_stack([races, e.grid.to_numpy(float)] + [(e.compound == c).to_numpy(float) for c in comps])
        y = e.lap_time.to_numpy(float)
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ b
        cov = (r @ r / max(len(y) - X.shape[1], 1)) * np.linalg.pinv(X.T @ X)
        out[era] = {c: {"s": round(float(b[-len(comps) + i]), 3),
                        "se": round(float(np.sqrt(cov[-len(comps) + i, -len(comps) + i])), 3),
                        "n": int((e.compound == c).sum())} for i, c in enumerate(comps)}
        out[era]["per_grid_slot_s"] = round(float(b[races.shape[1]]), 3)
    return out
