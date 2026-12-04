"""Lap-to-lap noise that persists: a slow lap tends to be followed by another (traffic, a struggling set).

Residuals from each race's own fitted curve, within stints, are pooled into autocorrelations rho_k for
k = 1..5. An AR(1) process has rho_k = phi^k, but each stint's residuals are centred on the stint's own
mean, which pulls every rho_k down by about the variance of that mean (large for short, persistent stints).
So phi is chosen so that the expected centred autocorrelations of AR(1) stints of the observed lengths match
the observed ones in sum over k = 1..5. Matching the sum rather than lag 1 alone keeps the slowly decaying
tail that drives race-total spread.
"""
from functools import lru_cache
from typing import Dict

import numpy as np
import pandas as pd

from strategy_engine.model.linear import RaceFit, key_of

MIN_STINT_LAPS, MAX_LAG, PHI_MAX = 8, 5, 0.95


def _residuals(d: pd.DataFrame, fit: RaceFit, bps: Dict[str, int], fuel: float) -> np.ndarray:
    p = fit.params.get(d.compound.iloc[0])
    if p is None or d.driver.iloc[0] not in fit.driver_offset:
        return np.array([])
    bp = bps.get(key_of(d.compound.iloc[0], d.grade.iloc[0] if "grade" in d else None), 99)
    age = d.tire_age.to_numpy(float)
    pred = (fit.driver_offset[d.driver.iloc[0]] + p["offset"] + p["b1"] * age + p["b2"] * np.maximum(0.0, age - bp)
            + fuel * (d.race_laps - d.lap).to_numpy(float) + fit.warmup * (d.stint_lap == 1).to_numpy(float))
    r = d.lap_time.to_numpy(float) - pred
    return r - r.mean()


@lru_cache(maxsize=4096)
def _centred_lag_sums(n: int, phi: float) -> np.ndarray:
    """E[sum_t r_t r_(t+k)] for k = 0..MAX_LAG, r = AR(1) path of length n (unit variance) minus its mean."""
    i = np.arange(n)
    cov = phi ** np.abs(i[:, None] - i[None, :])
    m = np.eye(n) - 1.0 / n
    c = m @ cov @ m
    return np.array([np.trace(c, offset=k) for k in range(MAX_LAG + 1)])


def _expected_target(lengths: Dict[int, int], phi: float) -> float:
    num = sum(cnt * _centred_lag_sums(n, round(phi, 6)) for n, cnt in lengths.items())
    den = np.array([sum(cnt * (n - k) for n, cnt in lengths.items()) for k in range(MAX_LAG + 1)])
    acov = num / den
    return float(np.sum(acov[1:] / acov[0]))


def estimate_ar1(clean: pd.DataFrame, fits: Dict[int, RaceFit], bps: Dict[str, int], fuel: float) -> float:
    num, den = np.zeros(MAX_LAG + 1), np.zeros(MAX_LAG + 1)
    lengths: Dict[int, int] = {}
    for (sk, _, _), d in clean.sort_values("lap").groupby(["session_key", "driver", "stint"]):
        if len(d) < MIN_STINT_LAPS or int(sk) not in fits:
            continue
        if not (np.diff(d.lap.to_numpy()) == 1).all():
            continue  # a gap (dropped lap) breaks the lag structure
        r = _residuals(d, fits[int(sk)], bps, fuel)
        if not len(r):
            continue
        lengths[len(r)] = lengths.get(len(r), 0) + 1
        for k in range(MAX_LAG + 1):
            num[k] += float(r[k:] @ r[:len(r) - k])
            den[k] += len(r) - k
    if den[0] == 0 or num[0] <= 0:
        return 0.0
    acov = num / np.maximum(den, 1)
    target = float(np.sum(acov[1:] / acov[0]))
    f = lambda phi: _expected_target(lengths, phi) - target
    if f(0.0) >= 0:
        return 0.0
    if f(PHI_MAX) < 0:
        return PHI_MAX
    lo, hi = 0.0, PHI_MAX
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
    return round((lo + hi) / 2, 4)
