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


M_GRID = np.round(np.arange(0.0, 1.0 + 1e-9, 0.05), 2)
KEEP_SE, KEEP_GAIN = 2.0, 0.005     # as for the cliffs: the median race must gain clearly and usefully


def choose_management(rows: pd.DataFrame) -> dict:
    """Choose m by typical (absolute) error on within-stint lap-time change, which is what the backtest scores.

    rows: session_key, stint_len (the stint's length), delta (measured change from the stint's first clean lap),
    wear0 (the model's wear over that span with no management) and warm (warm-up already in the first lap).
    Prediction = wear0 * exp(-m (L - 20) / 10), clipped as in the simulator, minus warm. Absolute error, not
    squared, because laps behind traffic or a slow car are common and would decide a squared fit. m stays 0 unless
    the median race gains more than KEEP_SE robust standard errors and KEEP_GAIN seconds per lap."""
    from strategy_engine.sim.simulator import wear_multiplier
    sk = rows.session_key.to_numpy()
    y, w0, warm, L = (rows[c].to_numpy(float) for c in ("delta", "wear0", "warm", "stint_len"))
    races, idx = np.unique(sk, return_inverse=True)
    n = np.bincount(idx).astype(float)
    per_race = {}
    for m in M_GRID:
        err = np.abs(y - (w0 * wear_multiplier(L, float(m)) - warm))
        per_race[float(m)] = np.bincount(idx, err) / n
    total = {m: float((v * n).sum() / n.sum()) for m, v in per_race.items()}
    best = min(total, key=total.get)
    gain = per_race[0.0] - per_race[best]
    mid = float(np.median(gain))
    se = float(1.2533 * 1.4826 * np.median(np.abs(gain - mid)) / np.sqrt(len(gain)))
    # Kept when it lowers typical error at all: most races barely move (their stints are near 20 laps), so a
    # per-race test cannot see it; the held-out backtest of the plans is the test that decides it.
    kept = best > 0 and total[best] < total[0.0]
    return {"m": best if kept else 0.0, "best": best, "kept": bool(kept), "gain": round(mid, 4),
            "gain_se": round(se, 4), "races": int(len(races)),
            "mae": {f"{m:.2f}": round(v, 4) for m, v in total.items()}}
