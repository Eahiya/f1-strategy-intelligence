"""Per-race least-squares design shared by the fuel and degradation fits."""
from dataclasses import dataclass, field
from typing import Dict, Optional

import numpy as np
import pandas as pd

REF_ORDER = ("MEDIUM", "HARD", "SOFT")


def key_of(compound: str, grade) -> str:
    return grade if isinstance(grade, str) and grade else compound


@dataclass
class RaceFit:
    session_key: int
    circuit: str
    ref: str
    driver_offset: Dict[str, float]
    params: Dict[str, dict]          # label -> {offset, b1, b2, se_offset, se_b1, se_b2, n_stints, key}
    residual_sd: float
    sse: float
    n: int
    fuel_coef: Optional[float] = None
    extra: dict = field(default_factory=dict)


def design(d: pd.DataFrame, bps: Dict[str, int], with_fuel: bool):
    labels = [c for c in REF_ORDER if (d.compound == c).any()]
    ref = labels[0]
    keys = {c: key_of(c, d.loc[d.compound == c, "grade"].iloc[0]) for c in labels}
    drivers = sorted(d.driver.unique())
    cols, names = [], []
    for drv in drivers:
        cols.append((d.driver == drv).to_numpy(float)); names.append(("drv", drv))
    age = d.tire_age.to_numpy(float)
    for c in labels:
        m = (d.compound == c).to_numpy(float)
        if c != ref:
            cols.append(m); names.append(("off", c))
        cols.append(m * age); names.append(("b1", c))
        bp = bps.get(keys[c])
        if bp is not None:
            h = m * np.maximum(0.0, age - bp)
            if h.any():
                cols.append(h); names.append(("b2", c))
    if with_fuel:
        cols.append((d.race_laps - d.lap).to_numpy(float)); names.append(("fuel", None))
    return np.column_stack(cols), names, ref, keys


def fit_race(d: pd.DataFrame, fuel: float, bps: Dict[str, int], with_fuel: bool = False) -> RaceFit:
    X, names, ref, keys = design(d, bps, with_fuel)
    y = d.lap_time.to_numpy(float)
    if not with_fuel:
        y = y - fuel * (d.race_laps - d.lap).to_numpy(float)
    coef, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    n, k = X.shape
    sse = float(resid @ resid)
    sigma2 = sse / max(n - rank, 1)
    cov = sigma2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    val = {nm: (coef[i], se[i]) for i, nm in enumerate(names)}
    params = {}
    for c in keys:
        sub = d[d.compound == c]
        params[c] = {
            "key": keys[c],
            "offset": float(val.get(("off", c), (0.0, 0.0))[0]),
            "se_offset": float(val.get(("off", c), (0.0, 0.0))[1]),
            "b1": float(val[("b1", c)][0]), "se_b1": float(val[("b1", c)][1]),
            "b2": float(val.get(("b2", c), (0.0, 0.0))[0]), "se_b2": float(val.get(("b2", c), (0.0, 0.0))[1]),
            "n_stints": int(sub.groupby(["driver", "stint"]).ngroups),
        }
    drv = {nm[1]: float(coef[i]) for i, nm in enumerate(names) if nm[0] == "drv"}
    return RaceFit(session_key=int(d.session_key.iloc[0]), circuit=d.circuit.iloc[0], ref=ref,
                   driver_offset=drv, params=params, residual_sd=float(np.sqrt(sigma2)), sse=sse, n=n,
                   fuel_coef=float(val[("fuel", None)][0]) if with_fuel else None)
