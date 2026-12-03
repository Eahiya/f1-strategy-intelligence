"""Fuel-effect estimation (seconds per lap of fuel remaining)."""
from typing import Dict, Optional

import numpy as np
import pandas as pd

from strategy_engine.model.linear import fit_race

FUEL_RANGE = (0.02, 0.12)


def _identifiable(d: pd.DataFrame) -> bool:
    first_stop = d[d.stint > 1].groupby("driver").lap.min()
    return first_stop.nunique() >= 3


def estimate_fuel_effect(laps: pd.DataFrame, bps: Optional[Dict[str, int]] = None) -> float:
    """Median over races of the laps_remaining coefficient in a per-race fit with driver fixed effects."""
    clean = laps[laps.clean & laps.lap_time.notna()]
    coefs = []
    for _, d in clean.groupby("session_key"):
        if len(d) < 50 or not _identifiable(d):
            continue
        coefs.append(fit_race(d, 0.0, bps or {}, with_fuel=True).fuel_coef)
    if not coefs:
        raise ValueError("no race allows the fuel effect to be identified")
    est = float(np.median(coefs))
    if not FUEL_RANGE[0] <= est <= FUEL_RANGE[1]:
        raise ValueError(f"fuel effect {est:.4f} s/lap outside plausible range {FUEL_RANGE}")
    return est
