"""Pooled, fuel-corrected tyre degradation model.

lap_time = base_lap[circuit] + offset[compound] + b1*age + b2*max(0, age - breakpoint)
           + fuel_s_per_lap * laps_remaining
Per-race OLS fits (driver fixed effects) are pooled across races, circuits and Pirelli grades by a
hierarchical Bayesian model (model/hierarchy.py, fitted offline with NumPyro). The circuit curve is the
posterior mean; the simulator draws next-race parameters from the posterior predictive.
"""
import time
from typing import Dict, Optional

import numpy as np
import pandas as pd

from strategy_engine.config import DRY_COMPOUNDS
from strategy_engine.model.fuel import estimate_fuel_effect
from strategy_engine.model.linear import RaceFit, fit_race, key_of
from strategy_engine.model.management import choose_management
from strategy_engine.model.noise import estimate_ar1

BP_GRID = range(8, 46)
PARAMS = ("offset", "b1", "b2")
STATUS_RATIO_CLIP = (0.9, 2.0)
MIN_RACE_STINTS, MIN_RACE_LAPS = 3, 20  # least data for a race to contribute a compound's parameters
MIN_REPEAT_CELLS = 10  # fewer repeated circuit/compound pairs than this: season spread comes from an earlier era
MIN_KEY_STINTS = 40  # a Pirelli grade seen in fewer stints in an era is pooled under its label instead


def _clean(laps: pd.DataFrame) -> pd.DataFrame:
    """Clean dry laps, with stint_lap = laps since the stint began (0 = race start or pit-out lap)."""
    span = laps.groupby(["session_key", "driver", "stint"]).lap
    start = span.transform("min")
    laps = laps.assign(stint_lap=laps.lap - start, stint_len=span.transform("max") - start + 1)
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


CLIFF_FOLDS = 5
CLIFF_MIN_SE = 2.0     # a cliff must beat steady wear by this many standard errors across races
CLIFF_MIN_GAIN = 0.005  # and by at least this much a lap (s): smaller gains are not worth a cliff in the plans


def _stint_changes(clean: pd.DataFrame, fuel: float) -> pd.DataFrame:
    """Fuel-corrected change in lap time from each stint's first clean lap, with tyre ages: what the backtest
    scores a tyre curve on."""
    c = clean.assign(fc=clean.lap_time - fuel * (clean.race_laps - clean.lap)).sort_values("lap")
    g = c.groupby(["session_key", "driver", "stint"])
    c = c.assign(delta=c.fc - g.fc.transform("first"), age0=g.tire_age.transform("first"),
                 key=_key_column(c))
    return c[c.tire_age > c.age0]


def _curve_change(b1, b2, bp, age, age0):
    hinge = (lambda a: np.maximum(0.0, a - bp)) if bp is not None else (lambda a: 0.0)
    return b1 * (age - age0) + b2 * (hinge(age) - hinge(age0))


def choose_cliffs(clean: pd.DataFrame, fuel: float, bps: Dict[str, int]):
    """Keep a compound's cliff only if it predicts held-out races better than steady wear.

    The breakpoint search minimises in-sample error, which a model with an extra term never loses, so it finds a
    cliff for every compound. Here races are split into CLIFF_FOLDS folds; each fold's within-stint lap-time
    changes are predicted from the median per-race curve of the other folds, once with the cliff and once with
    steady wear, and the cliff stays only if it is clearly better: the median race's gain beats CLIFF_MIN_SE robust
    standard errors and CLIFF_MIN_GAIN. Median and MAD, not mean and SD, because one race with broken stint records
    (every car on one set, as OpenF1 has 2024 Monaco) would otherwise decide it. Returns (kept breakpoints, report)."""
    with_cliff, steady = fit_races(clean, fuel, bps), fit_races(clean, fuel, {})
    changes = _stint_changes(clean, fuel)
    races = sorted(with_cliff)
    fold = {sk: i % CLIFF_FOLDS for i, sk in enumerate(races)}
    kept, report = {}, []
    for key, bp in sorted(bps.items()):
        rows = changes[changes.key == key]
        per_race = {}    # session -> {variant: mean absolute error}
        for f in range(CLIFF_FOLDS):
            test = rows[rows.session_key.map(fold) == f]
            if test.empty:
                continue
            preds = {}
            for name, fits, b in (("cliff", with_cliff, bp), ("steady", steady, None)):
                ps = [p for sk, fit in fits.items() if fold[sk] != f for p in fit.params.values()
                      if p["key"] == key and p["n_stints"] >= MIN_RACE_STINTS]
                if ps:
                    b1, b2 = (float(np.median([p[k] for p in ps])) for k in ("b1", "b2"))
                    preds[name] = _curve_change(b1, b2, b, test.tire_age.to_numpy(float), test.age0.to_numpy(float))
            if len(preds) < 2:
                continue
            for sk, idx in test.groupby("session_key").indices.items():
                actual = test.delta.to_numpy()[idx]
                per_race[sk] = {k: float(np.mean(np.abs(v[idx] - actual))) for k, v in preds.items()}
        if len(per_race) < 3:
            continue
        gain = np.array([r["steady"] - r["cliff"] for r in per_race.values()])
        mid = float(np.median(gain))
        # standard error of a median, from the MAD (both scaled to match a normal spread)
        se = float(1.2533 * 1.4826 * np.median(np.abs(gain - mid)) / np.sqrt(len(gain)))
        keep = mid > max(CLIFF_MIN_SE * se, CLIFF_MIN_GAIN)   # clearly and usefully better
        if keep:
            kept[key] = bp
        report.append({"key": key, "breakpoint": int(bp), "kept": bool(keep), "races": len(per_race),
                       "mae_cliff": round(float(np.mean([r["cliff"] for r in per_race.values()])), 4),
                       "mae_steady": round(float(np.mean([r["steady"] for r in per_race.values()])), 4),
                       "gain": round(mid, 4), "gain_se": round(se, 4)})
    return kept, report


def fit_races(clean: pd.DataFrame, fuel: float, bps: Dict[str, int]) -> Dict[int, RaceFit]:
    return {int(sk): fit_race(d, fuel, bps) for sk, d in clean.groupby("session_key") if d.driver.nunique() >= 2}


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


def physical_wear(b1, b2):
    """Wear rates a tyre can have: no slower-is-faster. The hierarchy's predictive draws are normal, so a
    compound that barely wears gets draws where it quickens as it ages, which then resets at every stop and
    swings single simulated races by minutes. Wear before the cliff is floored at zero, and the extra wear
    after it at minus that, so the tyre never improves with age."""
    b1 = np.maximum(np.asarray(b1, float), 0.0)
    return b1, np.maximum(np.asarray(b2, float), -b1)


def _pool_hierarchically(per: dict, bps: Dict[str, int], n_draws: int, seed_parts, sigma_priors=None):
    """Fit the race -> circuit -> grade/label hierarchy for each parameter.

    per: {circuit: {label: [race param dicts]}}. Returns (circuits, bootstrap, global, diagnostics) in the
    model.json shapes. sigma_priors: {param: (mean, sd)} of season-to-season spread, used for an era where
    fewer than MIN_REPEAT_CELLS circuit/compound pairs have more than one race. A compound key seen in fewer than MIN_KEY_STINTS stints is pooled under its label.
    The reference compound's offset is 0 by definition, so MEDIUM offsets are not modelled."""
    from strategy_engine.model.hierarchy import fit_hierarchy  # fitting only: keeps jax out of the live API

    nst = {(c, l): int(sum(e["n_stints"] for e in es)) for c, ls in per.items() for l, es in ls.items()}
    keys = {(c, l): es[-1]["key"] for c, ls in per.items() for l, es in ls.items()}
    key_stints: Dict[str, int] = {}
    for cl, k in keys.items():
        key_stints[k] = key_stints.get(k, 0) + nst[cl]
    raw_key = dict(keys)
    keys = {cl: (k if key_stints[k] >= MIN_KEY_STINTS else cl[1]) for cl, k in keys.items()}

    fits, diag = {}, {}
    for p in PARAMS:
        # A race with no laps past the cliff, or a compound without one, says nothing about b2 (its b2 is 0 with
        # no error): left in, it would pull the pooled value to zero.
        rows = [dict(circuit=c, label=l, key=keys[(c, l)], y=e[p], se=e[f"se_{p}"])
                for (c, l) in keys for e in per[c][l]
                if not (p == "offset" and (l == "MEDIUM" or not e.get("offset_valid", True)))
                and not (p == "b2" and e["se_b2"] == 0)]
        if not rows:
            continue
        obs = pd.DataFrame(rows)
        repeats = int((obs.groupby(["circuit", "label"]).size() > 1).sum())
        prior = (sigma_priors or {}).get(p) if repeats < MIN_REPEAT_CELLS else None
        t0 = time.time()
        fits[p] = fit_hierarchy(obs, seed=f"{seed_parts}-{p}", n_draws=n_draws, sigma_prior=prior)
        diag[p] = {"rhat_max": round(fits[p].rhat_max, 4), "divergence_frac": round(fits[p].divergence_frac, 4),
                   "sigma_season": [round(v, 5) for v in fits[p].sigma_season], "sigma_prior_carried": prior is not None}
        print(f"[pipeline] hierarchy {seed_parts[0]} {p}: {len(rows)} races, r-hat {fits[p].rhat_max:.3f}, "
              f"divergent {fits[p].divergence_frac:.1%}, {time.time() - t0:.1f}s", flush=True)

    def group_value(p, g, members):
        if p == "offset":
            meds = sum(nst[cl] for cl in members if cl[1] == "MEDIUM")
            others = sum(nst[cl] for cl in members if cl[1] != "MEDIUM")
            gm = fits["offset"].group_mean.get(g) if "offset" in fits else None
            if gm is None:
                return 0.0
            return gm * others / (meds + others) if meds + others else gm
        return fits[p].group_mean[g] if p in fits and g in fits[p].group_mean else 0.0

    def breakpoint_of(g, members):
        fallback = int(np.median(list(bps.values()))) if bps else max(BP_GRID)   # no cliff anywhere: b2 is 0
        return int(bps.get(g, bps.get(raw_key[members[0]], fallback)))

    glob = {}
    for group_of in (lambda cl: cl[1], lambda cl: keys[cl]):   # labels first, then grades
        groups: Dict[str, list] = {}
        for cl in keys:
            groups.setdefault(group_of(cl), []).append(cl)
        for g, members in groups.items():
            if g in glob:
                continue
            vals = {p: float(group_value(p, g, members)) for p in PARAMS}
            vals["b1"], vals["b2"] = (float(v) for v in physical_wear(vals["b1"], vals["b2"]))
            glob[g] = {**{p: round(vals[p], 5) for p in PARAMS},
                       "breakpoint": breakpoint_of(g, members), "n_stints": int(sum(nst[cl] for cl in members))}

    circuits, boots = {}, {}
    for cl in keys:
        c, label = cl
        g = glob[keys[cl]]
        mean, cols = {}, []
        for p in PARAMS:
            f = fits.get(p)
            if f is not None and cl in f.circuit_mean:
                mean[p] = f.circuit_mean[cl]
                cols.append(np.asarray(f.draws[cl], float))
            else:  # reference offset, or an offset no race here identifies: the pooled value
                mean[p] = 0.0 if (p == "offset" and label == "MEDIUM") else g[p]
                cols.append(np.full(n_draws, mean[p]))
        i1, i2 = PARAMS.index("b1"), PARAMS.index("b2")
        cols[i1], cols[i2] = physical_wear(cols[i1], cols[i2])
        mean["b1"], mean["b2"] = (float(v) for v in physical_wear(mean["b1"], mean["b2"]))
        circuits.setdefault(c, {})[label] = {
            **{p: round(float(mean[p]), 5) for p in PARAMS}, "breakpoint": g["breakpoint"],
            "weight_local": round(float(fits["b1"].weight_local[cl]), 4) if "b1" in fits else 0.0,
            "n_stints": nst[cl], "key": keys[cl]}
        boots.setdefault(c, {})[label] = np.round(np.column_stack(cols), 5).tolist()
    return circuits, boots, glob, diag


def _management(era_laps: pd.DataFrame, model: dict, facts: dict, era: str) -> dict:
    """Tyre management for one era, chosen on within-stint lap-time change against this model's own wear curves
    (see choose_management). Circuits without a fitted base lap are left out, as in the backtest."""
    from strategy_engine.eval.backtest import _model_pred, stint_deltas
    from strategy_engine.sim.simulator import compound_params
    rows = stint_deltas(era_laps, model["fuel_s_per_lap"])
    rows = rows[rows.circuit.isin(model["base_lap"][era]) & rows.circuit.isin(facts.get(era, {}))]
    # only compounds with a fitted curve (a few laps on one set give none)
    has = {(c, k): compound_params(model, facts[era][c], era, c, k) is not None
           for c, k in rows[["circuit", "compound"]].drop_duplicates().itertuples(index=False)}
    rows = rows[[has[(c, k)] for c, k in zip(rows.circuit, rows.compound)]]
    if rows.empty or rows.session_key.nunique() < 3:
        return {"m": 0.0, "kept": False}
    plain = {**model, "management": {}, "warmup_s": {}}
    rows = rows.assign(wear0=_model_pred(rows, plain, facts),
                       warm=np.where(rows.anchor_warm, model["warmup_s"].get(era, 0.0), 0.0))
    return choose_management(rows)


def fit_model(laps: pd.DataFrame, facts: dict, exclude_session: Optional[int] = None, n_boot: int = 200,
              seed: int = 0, cache: Optional[dict] = None) -> dict:
    cache = cache if cache is not None else {}
    model = {"fuel_s_per_lap": {}, "global": {}, "circuits": {}, "residual_sd": {}, "base_lap": {},
             "bootstrap": {}, "breakpoints": {}, "warmup_s": {}, "hierarchy": {},
             "management": {}, "noise_ar1": {}}
    sigma_priors = None
    for era, el in laps.groupby("era"):   # eras in time order: a later era can borrow season spread
        clean = _clean(el)
        if era not in cache:
            fuel0 = estimate_fuel_effect(clean)
            bps = search_breakpoints(clean, fuel0)
            # Every cliff the search finds is kept. On held-out races none predicts wear clearly better than
            # steady wear (the report says so), but without them the simulator calls most two-stop races
            # one-stop and its pit laps drift ~4.5 laps further from the real ones: the cliff stands in for
            # what ends real stints (tyre saving, teams only running long on tyres that last).
            _, cliffs = choose_cliffs(clean, estimate_fuel_effect(clean, bps), bps)
            fuel = estimate_fuel_effect(clean, bps)
            cache[era] = {"fuel": fuel, "bps": bps, "cliffs": cliffs, "fits": fit_races(clean, fuel, bps)}
        fuel, bps = cache[era]["fuel"], cache[era]["bps"]
        model.setdefault("cliffs", {})[era] = cache[era].get("cliffs", [])
        fits = {sk: f for sk, f in cache[era]["fits"].items() if sk != exclude_session}
        model["fuel_s_per_lap"][era] = fuel
        model["warmup_s"][era] = round(float(np.median([f.warmup for f in fits.values()])), 4) if fits else 0.0
        model["breakpoints"][era] = bps
        clean_fit = clean if exclude_session is None else clean[clean.session_key != exclude_session]
        model["noise_ar1"][era] = estimate_ar1(clean_fit, fits, bps, fuel)
        print(f"[pipeline] lap noise persistence {era}: phi={model['noise_ar1'][era]:.2f}")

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
        circuits, boots, glob, diag = _pool_hierarchically(per, bps, n_boot, (era, exclude_session), sigma_priors)
        sigma_priors = {p: tuple(d["sigma_season"]) for p, d in diag.items() if not d["sigma_prior_carried"]} or sigma_priors
        model["global"][era], model["hierarchy"][era] = glob, diag
        resid, base = {}, {}
        for c in per:
            cf = [f for f in fits.values() if f.circuit == c]
            resid[c] = round(float(np.sqrt(np.average([f.residual_sd ** 2 for f in cf], weights=[f.n for f in cf]))), 4)
            pref = [f for f in cf if f.ref == "MEDIUM"] or cf
            base[c] = round(float(np.mean([_top10_base(f, el[el.session_key == f.session_key]) for f in pref])), 4)
        model["circuits"][era], model["bootstrap"][era] = circuits, boots
        model["residual_sd"][era], model["base_lap"][era] = resid, base
        model["management"][era] = _management(el if exclude_session is None else el[el.session_key != exclude_session],
                                                model, facts, era)
        print(f"[pipeline] management {era}: m={model['management'][era]['m']:.2f} per 10 laps")
    from strategy_engine.model.start import estimate_start_cost
    start = estimate_start_cost(laps, exclude_session=exclude_session)
    model["start"] = start
    model["start_s"] = {era: {c: v["s"] for c, v in d.items() if isinstance(v, dict)} for era, d in start.items()}
    model["sc_lap_factor"] = _status_factor(laps, "SC") or 1.4
    model["vsc_lap_factor"] = _status_factor(laps, "VSC") or 1.3
    return model
