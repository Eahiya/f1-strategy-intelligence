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
    warmup: float = 0.0              # extra time on the first flying lap of a stint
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


def _lstsq(X, y):
    coef, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    sse = float(resid @ resid)
    sigma2 = sse / max(len(y) - rank, 1)
    se = np.sqrt(np.clip(np.diag(sigma2 * np.linalg.pinv(X.T @ X)), 0, None))
    return coef, se, sse, sigma2


def _deg_design(d: pd.DataFrame, bps: Dict[str, int], labels, keys):
    """Per-compound age slope and post-breakpoint hinge columns."""
    age = d.tire_age.to_numpy(float)
    cols, names = [], []
    for c in labels:
        m = (d.compound == c).to_numpy(float)
        cols.append(m * age); names.append(("b1", c))
        bp = bps.get(keys[c])
        if bp is not None:
            h = m * np.maximum(0.0, age - bp)
            if h.any():
                cols.append(h); names.append(("b2", c))
    return cols, names


def _linked_to(d: pd.DataFrame, ref: str) -> set:
    """Compounds whose offset against `ref` the data identifies. With a fixed effect per driver, an
    offset is only measured through drivers who ran both compounds (directly or via a chain of
    compounds). If every driver ran one compound all race, the compound column is a sum of driver
    columns and least squares returns an arbitrary number with a tiny standard error."""
    linked, frontier = {ref}, {ref}
    by_driver = d.groupby("driver").compound.agg(lambda s: set(s.unique()))
    while frontier:
        nxt = set()
        for comps in by_driver:
            if comps & frontier:
                nxt |= comps - linked
        linked |= nxt
        frontier = nxt
    return linked


def fit_race(d: pd.DataFrame, fuel: float, bps: Dict[str, int], with_fuel: bool = False) -> RaceFit:
    """Per-race fit. With with_fuel, one pass with driver fixed effects and a fuel column (used only
    to estimate the fuel effect: within a stint, age and laps remaining move together, so fuel needs
    between-stint variation). Otherwise two passes: (1) degradation slopes with a fixed effect per
    driver stint, so they are identified within stints only and level shifts between stints (track
    evolution, traffic, engine modes) cannot leak into them; (2) compound offsets and driver offsets
    with the slopes held fixed."""
    if with_fuel:
        return _fit_single_pass(d, fuel, bps, with_fuel=True)
    labels = [c for c in REF_ORDER if (d.compound == c).any()]
    ref = labels[0]
    keys = {c: key_of(c, d.loc[d.compound == c, "grade"].iloc[0]) for c in labels}
    y = d.lap_time.to_numpy(float) - fuel * (d.race_laps - d.lap).to_numpy(float)

    stint_id = d.driver.astype(str) + "#" + d.stint.astype(str)
    fe = [(stint_id == s).to_numpy(float) for s in sorted(stint_id.unique())]
    dcols, dnames = _deg_design(d, bps, labels, keys)
    # Tyres come up to temperature on the first flying lap after the out-lap: a step, not a slope.
    if "stint_lap" in d and (d.stint_lap == 1).any() and (d.stint_lap > 1).any():
        dcols.append((d.stint_lap == 1).to_numpy(float)); dnames.append(("warm", None))
    coef1, se1, sse1, _ = _lstsq(np.column_stack(fe + dcols), y)
    deg = {nm: (coef1[len(fe) + i], se1[len(fe) + i]) for i, nm in enumerate(dnames)}
    y2 = y - (np.column_stack(dcols) @ coef1[len(fe):] if dcols else 0.0)

    drivers = sorted(d.driver.unique())
    cols = [(d.driver == drv).to_numpy(float) for drv in drivers]
    onames = [c for c in labels if c != ref]
    cols += [(d.compound == c).to_numpy(float) for c in onames]
    coef2, se2, sse2, sigma2 = _lstsq(np.column_stack(cols), y2)
    off = {c: (coef2[len(drivers) + i], se2[len(drivers) + i]) for i, c in enumerate(onames)}
    identified = _linked_to(d, ref)

    params = {}
    for c in labels:
        sub = d[d.compound == c]
        params[c] = {
            "key": keys[c],
            "offset": float(off.get(c, (0.0, 0.0))[0]), "se_offset": float(off.get(c, (0.0, 0.0))[1]),
            "b1": float(deg[("b1", c)][0]), "se_b1": float(deg[("b1", c)][1]),
            "b2": float(deg.get(("b2", c), (0.0, 0.0))[0]), "se_b2": float(deg.get(("b2", c), (0.0, 0.0))[1]),
            "n_stints": int(sub.groupby(["driver", "stint"]).ngroups), "n_laps": int(len(sub)),
            "offset_valid": c in identified,
        }
    drv = {drv: float(coef2[i]) for i, drv in enumerate(drivers)}
    warm = float(deg.get(("warm", None), (0.0, 0.0))[0])
    # sse of the slope pass drives breakpoint selection; residual_sd is the full model's lap noise.
    return RaceFit(session_key=int(d.session_key.iloc[0]), circuit=d.circuit.iloc[0], ref=ref,
                   driver_offset=drv, params=params, residual_sd=float(np.sqrt(sigma2)), sse=sse1, n=len(y),
                   warmup=warm)


def _fit_single_pass(d: pd.DataFrame, fuel: float, bps: Dict[str, int], with_fuel: bool = False) -> RaceFit:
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
