"""Tyre management: drivers planning a long stint drive more gently, so their tyres wear more slowly.

For each stint with enough clean laps, take its within-stint wear rate (fuel-corrected lap time against tyre
age, after removing that race's fitted cliff term) and its planned length L. Fit

    slope = b[circuit, compound] * exp(-m * (L - 20) / 10)

by weighted least squares, with one b per circuit and compound so faster-wearing tracks do not masquerade as
short-stint tracks. m > 0 means every 10 extra planned laps cut the wear rate by a factor exp(-m).
A bootstrap over races gives a 95% interval; m is set to 0 when that interval includes 0.
"""
from typing import Dict, Tuple

import numpy as np
import pandas as pd

from strategy_engine.model.linear import RaceFit, key_of

L_REF, L_SCALE = 20.0, 10.0
GRID = np.round(np.arange(-0.5, 1.0 + 1e-9, 0.01), 2)
MIN_STINT_LAPS = 8
N_BOOT = 200


def stint_slopes(clean: pd.DataFrame, fits: Dict[int, RaceFit], bps: Dict[str, int], fuel: float) -> pd.DataFrame:
    """One row per stint: session_key, group (circuit|compound), slope, n (clean laps), L (planned length)."""
    rows = []
    for (sk, drv, st), d in clean.groupby(["session_key", "driver", "stint"]):
        if len(d) < MIN_STINT_LAPS or int(sk) not in fits:
            continue
        comp = d.compound.iloc[0]
        p = fits[int(sk)].params.get(comp)
        if p is None:
            continue
        bp = bps.get(key_of(comp, d.grade.iloc[0] if "grade" in d else None), bps.get(comp, 99))
        age = d.tire_age.to_numpy(float)   # as in the per-race fit, so its cliff term lines up
        y = ((d.lap_time - fuel * (d.race_laps - d.lap)).to_numpy(float) - p["b2"] * np.maximum(0.0, age - bp)
             - fits[int(sk)].warmup * (d.stint_lap == 1).to_numpy(float))  # warm-up lap would tilt short stints
        xc = age - age.mean()
        if xc @ xc <= 0:
            continue
        rows.append(dict(session_key=int(sk), group=f"{d.circuit.iloc[0]}|{comp}", slope=float(xc @ (y - y.mean()) / (xc @ xc)),
                         n=len(d), L=int(d.stint_len.iloc[0])))
    return pd.DataFrame(rows, columns=["session_key", "group", "slope", "n", "L"])


def _best_m(s: pd.DataFrame) -> float:
    g = s.group.astype("category").cat.codes.to_numpy()
    w, y, L = s.n.to_numpy(float), s.slope.to_numpy(float), s.L.to_numpy(float)
    n_g = g.max() + 1
    best, best_sse = 0.0, np.inf
    for m in GRID:
        f = np.exp(-m * (L - L_REF) / L_SCALE)
        num = np.bincount(g, w * y * f, n_g)
        den = np.bincount(g, w * f * f, n_g)
        b = np.divide(num, den, out=np.zeros(n_g), where=den > 0)
        sse = float(np.sum(w * (y - b[g] * f) ** 2))
        if sse < best_sse - 1e-15:
            best, best_sse = float(m), sse
    return best


def estimate_management(clean: pd.DataFrame, fits: Dict[int, RaceFit], bps: Dict[str, int],
                        fuel: float) -> Tuple[float, Tuple[float, float]]:
    """(m, (lo, hi)): m is 0.0 when the 95% interval includes 0."""
    s = stint_slopes(clean, fits, bps, fuel)
    if len(s) < 10 or s.L.nunique() < 3:
        return 0.0, (0.0, 0.0)
    m = _best_m(s)
    rng = np.random.default_rng(0)
    races = s.session_key.unique()
    by_race = {k: d for k, d in s.groupby("session_key")}
    boot = [_best_m(pd.concat([by_race[k] for k in rng.choice(races, len(races))], ignore_index=True))
            for _ in range(N_BOOT)]
    lo, hi = (float(v) for v in np.percentile(boot, [2.5, 97.5]))
    return (0.0 if lo <= 0.0 <= hi else m), (lo, hi)
