"""Pooled, fuel-corrected tyre degradation model.

lap_time = base_lap[circuit] + offset[compound] + b1*age + b2*max(0, age - breakpoint)
           + fuel_s_per_lap * laps_remaining
Per-race OLS fits (driver fixed effects) are aggregated per circuit and shrunk toward the era-global
value for the compound's Pirelli grade (or label) with empirical-Bayes weights w = tau²/(tau² + se²).
"""
from typing import Dict, Optional

import numpy as np
import pandas as pd

from strategy_engine.config import DRY_COMPOUNDS
from strategy_engine.model.fuel import estimate_fuel_effect
from strategy_engine.model.linear import RaceFit, fit_race, key_of

BP_GRID = range(8, 46)
PARAMS = ("offset", "b1", "b2")
STATUS_RATIO_CLIP = (0.9, 2.0)
MIN_RACE_STINTS, MIN_RACE_LAPS = 3, 20  # least data for a race to contribute a compound's parameters
MIN_CIRCUIT_STINTS = 8  # least stints on a compound at a circuit for a circuit-specific curve
MIN_KEY_STINTS = 40  # a Pirelli grade seen in fewer stints in an era is pooled under its label instead


def _clean(laps: pd.DataFrame) -> pd.DataFrame:
    """Clean dry laps, with stint_lap = laps since the stint began (0 = race start or pit-out lap)."""
    start = laps.groupby(["session_key", "driver", "stint"]).lap.transform("min")
    laps = laps.assign(stint_lap=laps.lap - start)
    return laps[laps.clean & laps.lap_time.notna() & laps.compound.isin(DRY_COMPOUNDS)].copy()


def _key_column(d: pd.DataFrame) -> pd.Series:
    return pd.Series([key_of(c, g) for c, g in zip(d.compound, d.grade)], index=d.index)


def search_breakpoints(clean: pd.DataFrame, fuel: float) -> Dict[str, int]:
    clean = clean.assign(key=_key_column(clean))
    keys = sorted(clean.key.unique())
    races = {sk: d for sk, d in clean.groupby("session_key")}
    bps: Dict[str, int] = {}
    for key in keys:
        relevant = [d for d in races.values() if (d.key == key).any()]
        best, best_sse = None, np.inf
        for bp in sorted(BP_GRID, reverse=True):          # ties prefer later cliff
            trial = dict(bps, **{key: bp})
            sse = sum(fit_race(d, fuel, trial).sse for d in relevant)
            if sse < best_sse - 1e-9:
                best, best_sse = bp, sse
        bps[key] = best
    return bps


def fit_races(clean: pd.DataFrame, fuel: float, bps: Dict[str, int]) -> Dict[int, RaceFit]:
    return {int(sk): fit_race(d, fuel, bps) for sk, d in clean.groupby("session_key") if d.driver.nunique() >= 2}


def _weighted(vals, weights):
    vals, weights = np.asarray(vals, float), np.asarray(weights, float)
    return float(np.average(vals, weights=weights)) if weights.sum() > 0 else float(np.mean(vals))


def _pool(vals, se2s, n_stints):
    """Era-global value and between-circuit variance tau² for one parameter."""
    if not vals:
        return 0.0, 0.0
    mu = _weighted(vals, n_stints)
    tau2 = max(0.0, float(np.var(vals, ddof=1) - np.mean(se2s))) if len(vals) >= 2 else 0.0
    return mu, tau2


def _circuit_estimate(entries):
    """entries: list of race param dicts for one circuit+label. Returns (est dict, se² dict, n_stints)."""
    w = [e["n_stints"] for e in entries]
    est, se2 = {}, {}
    for p in PARAMS:
        vals = [e[p] for e in entries]
        # Sampling error only: season-to-season differences at a circuit are real variation
        # (different compounds, temperatures), not noise to be shrunk away.
        est[p] = _weighted(vals, w)
        se2[p] = float(np.mean([e[f"se_{p}"] ** 2 for e in entries]) / len(entries))
    return est, se2, int(sum(w))


def _top10_base(fit: RaceFit, laps_race: pd.DataFrame) -> float:
    fin = laps_race.drop_duplicates("driver").set_index("driver").finish_pos
    top = [d for d in fit.driver_offset if pd.notna(fin.get(d)) and fin.get(d) <= 10]
    vals = [fit.driver_offset[d] for d in (top or list(fit.driver_offset))]
    return float(np.median(vals))


def _status_factor(laps: pd.DataFrame, status: str) -> Optional[float]:
    ratios = []
    for _, d in laps.groupby(["session_key", "driver"]):
        green = d[d.clean].lap_time.median()
        in_pit = d.pit_in | d.pit_out | (d.pit_lane if "pit_lane" in d else False)
        s = d[(d.track_status == status) & ~in_pit].lap_time.dropna()
        if pd.notna(green) and len(s):
            ratios.extend((s / green).tolist())
    # Neutralisations usually start or end mid-lap, so many labelled laps are only partly slowed:
    # the mean ratio (clipped against timing artefacts) is the average cost of a labelled lap.
    return float(np.mean(np.clip(ratios, *STATUS_RATIO_CLIP))) if ratios else None


def entries_key(per: dict, cl) -> str:
    """The fitted key (grade or label) a circuit/label's race fits were made under."""
    return per[cl[0]][cl[1]][-1]["key"]


def fit_model(laps: pd.DataFrame, facts: dict, exclude_session: Optional[int] = None, n_boot: int = 200,
              seed: int = 0, cache: Optional[dict] = None) -> dict:
    rng = np.random.default_rng(seed)
    cache = cache if cache is not None else {}
    model = {"fuel_s_per_lap": {}, "global": {}, "circuits": {}, "residual_sd": {}, "base_lap": {},
             "bootstrap": {}, "breakpoints": {}, "warmup_s": {}}
    for era, el in laps.groupby("era"):
        clean = _clean(el)
        if era not in cache:
            fuel0 = estimate_fuel_effect(clean)
            bps = search_breakpoints(clean, fuel0)
            fuel = estimate_fuel_effect(clean, bps)
            cache[era] = {"fuel": fuel, "bps": bps, "fits": fit_races(clean, fuel, bps)}
        fuel, bps = cache[era]["fuel"], cache[era]["bps"]
        fits = {sk: f for sk, f in cache[era]["fits"].items() if sk != exclude_session}
        model["fuel_s_per_lap"][era] = fuel
        model["warmup_s"][era] = round(float(np.median([f.warmup for f in fits.values()])), 4) if fits else 0.0
        model["breakpoints"][era] = bps

        # gather per circuit/label
        per = {}
        for f in fits.values():
            for label, p in f.params.items():
                if p["n_stints"] < MIN_RACE_STINTS or p.get("n_laps", MIN_RACE_LAPS) < MIN_RACE_LAPS:
                    continue  # a slope from one or two short stints is noise with a falsely small SE
                e = dict(p)
                if f.ref != "MEDIUM":
                    e["offset_valid"] = False
                per.setdefault(f.circuit, {}).setdefault(label, []).append(e)
        local, se2, nst, keys = {}, {}, {}, {}
        for c, labels in per.items():
            for label, entries in labels.items():
                est, s2, n = _circuit_estimate(entries)
                valid_off = [e for e in entries if e.get("offset_valid", True)]
                if valid_off and len(valid_off) != len(entries):
                    est["offset"], s2["offset"] = (_circuit_estimate(valid_off)[0]["offset"],
                                                   _circuit_estimate(valid_off)[1]["offset"])
                elif not valid_off:
                    est["offset"], s2["offset"] = None, None
                local[(c, label)], se2[(c, label)], nst[(c, label)] = est, s2, n
                keys[(c, label)] = entries[-1]["key"]
        key_stints = {}
        for cl, k in keys.items():
            key_stints[k] = key_stints.get(k, 0) + nst[cl]
        keys = {cl: (k if key_stints[k] >= MIN_KEY_STINTS else cl[1]) for cl, k in keys.items()}

        # era-global per key and per label
        glob = {}
        # Labels first: a key that equals a label (no grade, or a rare grade folded into its label)
        # must use the label pool over every circuit, not a pool of just the circuits keyed that way.
        for group_of in (lambda cl: cl[1], lambda cl: keys[cl]):
            groups = {}
            for cl in local:
                groups.setdefault(group_of(cl), []).append(cl)
            for g, members in groups.items():
                if g in glob:
                    continue
                params, tau2 = {}, {}
                for p in PARAMS:
                    m = [cl for cl in members if local[cl][p] is not None]
                    params[p], tau2[p] = _pool([local[cl][p] for cl in m], [se2[cl][p] for cl in m],
                                               [nst[cl] for cl in m])
                bp = bps.get(g, bps.get(entries_key(per, members[0]), int(np.median(list(bps.values())))))
                glob[g] = {**{p: round(params[p], 5) for p in PARAMS}, "breakpoint": int(bp),
                           "tau2": tau2, "n_stints": int(sum(nst[cl] for cl in members))}
        model["global"][era] = {g: {k: v for k, v in p.items() if k != "tau2"} for g, p in glob.items()}

        circuits, boots, resid, base = {}, {}, {}, {}
        for (c, label), est in local.items():
            if nst[(c, label)] < MIN_CIRCUIT_STINTS:
                continue  # too little to stand on its own: the simulator falls back to the era pool
            g = glob[keys[(c, label)]]
            shrunk, weights = {}, {}
            for p in PARAMS:
                if est[p] is None:
                    shrunk[p], weights[p] = g[p], 0.0
                    continue
                t2, s2 = g["tau2"][p], se2[(c, label)][p]
                w = t2 / (t2 + s2) if (t2 + s2) > 0 else 0.0
                shrunk[p], weights[p] = w * est[p] + (1 - w) * g[p], w
            circuits.setdefault(c, {})[label] = {
                **{p: round(float(shrunk[p]), 5) for p in PARAMS}, "breakpoint": g["breakpoint"],
                "weight_local": round(float(weights["b1"]), 4), "n_stints": nst[(c, label)],
                "key": keys[(c, label)]}
            entries = per[c][label]
            draws = []
            for _ in range(n_boot):
                if len(entries) >= 2:
                    sample = [entries[i] for i in rng.integers(0, len(entries), len(entries))]
                    e_est = _circuit_estimate(sample)[0]
                    # Offsets come only from races that identify them, as in the point estimate.
                    valid = [e for e in sample if e.get("offset_valid", True)]
                    e_est["offset"] = _circuit_estimate(valid)[0]["offset"] if valid else est["offset"]
                else:
                    e = entries[0]
                    e_est = {p: e[p] + rng.normal(0, e[f"se_{p}"]) for p in PARAMS}
                    if not e.get("offset_valid", True):
                        e_est["offset"] = est["offset"]
                draws.append([round(float(weights[p] * (e_est[p] if est[p] is not None else g[p])
                                           + (1 - weights[p]) * g[p]), 5) for p in PARAMS])
            boots.setdefault(c, {})[label] = draws
        for c in per:
            cf = [f for f in fits.values() if f.circuit == c]
            resid[c] = round(float(np.sqrt(np.average([f.residual_sd ** 2 for f in cf], weights=[f.n for f in cf]))), 4)
            pref = [f for f in cf if f.ref == "MEDIUM"] or cf
            base[c] = round(float(np.mean([_top10_base(f, el[el.session_key == f.session_key]) for f in pref])), 4)
        model["circuits"][era], model["bootstrap"][era] = circuits, boots
        model["residual_sd"][era], model["base_lap"][era] = resid, base
    model["sc_lap_factor"] = _status_factor(laps, "SC") or 1.4
    model["vsc_lap_factor"] = _status_factor(laps, "VSC") or 1.3
    return model
