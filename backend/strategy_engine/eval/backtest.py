"""Leave-one-race-out evaluation of the strategy engine against baselines."""
from collections import Counter
from typing import Optional

import numpy as np
import pandas as pd

from strategy_engine.model import lgbm
from strategy_engine.model.degradation import fit_model
from strategy_engine.sim.optimizer import optimize
from strategy_engine.sim.simulator import (Strategy, compound_params, draw_scenarios, make_context, simulate,
                                           wear_multiplier)

DRY = ("SOFT", "MEDIUM", "HARD")
MIN_STINT_CLEAN = 4


def stint_deltas(laps: pd.DataFrame, fuel: dict) -> pd.DataFrame:
    """Within-stint, fuel-corrected lap time change relative to the stint's first clean lap."""
    span = laps.groupby(["session_key", "driver", "stint"]).lap
    start = span.transform("min")
    c = laps.assign(stint_start=start, stint_len=span.transform("max") - start + 1)
    c = c[c.clean & c.lap_time.notna() & c.compound.isin(DRY)].copy()
    c["fc"] = c.lap_time - c.era.map(fuel) * (c.race_laps - c.lap)
    c["laps_remaining"] = c.race_laps - c.lap
    g = c.sort_values("lap").groupby(["session_key", "driver", "stint"])
    c["n_in_stint"] = g.lap.transform("size")
    c = c[c.n_in_stint >= MIN_STINT_CLEAN]
    g = c.sort_values("lap").groupby(["session_key", "driver", "stint"])
    c["age_first"] = g.tire_age.transform("first")
    c["anchor_lap"] = g.lap.transform("first")
    c["anchor_warm"] = c.anchor_lap == c.stint_start + 1
    c["delta"] = c.fc - g.fc.transform("first")
    c["age_delta"] = c.tire_age - c.age_first
    return c[c.age_delta > 0]


def _hinge(age, bp):
    return np.maximum(0.0, age - bp)


def _model_pred(rows: pd.DataFrame, model: dict, facts: dict) -> np.ndarray:
    """Predicted change from the stint's first clean lap; if that lap was the warm-up lap, it carried
    the warm-up penalty, so later laps are that much quicker relative to it."""
    out = np.empty(len(rows))
    warm = model.get("warmup_s", {})
    mgmt = model.get("management", {})
    anchor = rows["anchor_warm"].to_numpy(bool) if "anchor_warm" in rows else np.zeros(len(rows), bool)
    length = rows["stint_len"].to_numpy(float) if "stint_len" in rows else np.full(len(rows), 20.0)
    for i, (era, circ, comp, age, a0) in enumerate(zip(rows.era, rows.circuit, rows.compound,
                                                      rows.tire_age, rows.age_first)):
        p = compound_params(model, facts[era][circ], era, circ, comp)
        out[i] = p["b1"] * (age - a0) + p["b2"] * (_hinge(age, p["breakpoint"]) - _hinge(a0, p["breakpoint"]))
        out[i] *= wear_multiplier(length[i], mgmt.get(era, {}).get("m", 0.0))
        if anchor[i]:
            out[i] -= warm.get(era, 0.0)
    return out


def _linear_slopes(train: pd.DataFrame) -> dict:
    s = {}
    for (era, comp), d in train.groupby(["era", "compound"]):
        x, y = d.age_delta.to_numpy(float), d.delta.to_numpy(float)
        s[(era, comp)] = float((x @ y) / (x @ x)) if (x @ x) > 0 else 0.0
    return s


def _err(pred, actual):
    e = np.asarray(pred) - np.asarray(actual)
    return {"mae": round(float(np.mean(np.abs(e))), 4), "rmse": round(float(np.sqrt(np.mean(e ** 2))), 4),
            "n": int(len(e))}


NEUTRALISED = ("RED", "SC", "VSC")   # most severe first


def neutralised_periods(race: pd.DataFrame) -> list:
    """Safety-car, virtual-safety-car and red-flag periods as lap ranges. A lap takes the most severe status that
    most of the field reported on it, so one driver's stray flag does not make a period."""
    if race.empty:
        return []
    share = pd.crosstab(race.lap, race.track_status, normalize="index")
    out = []
    for lap, row in share.iterrows():
        kind = next((k for k in NEUTRALISED if row.get(k, 0.0) > 0.5), None)
        if kind and out and out[-1]["kind"] == kind and out[-1]["last"] == lap - 1:
            out[-1]["last"] = int(lap)
        elif kind:
            out.append({"kind": kind, "first": int(lap), "last": int(lap)})
    return out


def _actual_strategies(race: pd.DataFrame):
    """Strategies of the classified top ten. OpenF1 often omits a finisher's last lap, or logs it with no stint
    (stint 0, UNKNOWN): unlabelled laps join the neighbouring stint, and only a complete lap record gets a
    race time (used for calibration)."""
    out = []
    R = int(race.race_laps.iloc[0])
    for drv, d in race.sort_values("lap").groupby("driver"):
        pos = d.finish_pos.iloc[0]
        if pd.isna(pos) or pos > 10:
            continue
        unlabelled = d.compound.eq("UNKNOWN")
        stint_id = d.stint.where(~unlabelled).ffill().bfill()
        stints = []
        for _, s in d.groupby(stint_id, sort=False):
            stints.append({"compound": s.compound[s.compound.ne("UNKNOWN")].iloc[0]
                           if s.compound.ne("UNKNOWN").any() else "UNKNOWN",
                           "laps": int(len(s)), "first": int(s.lap.min()), "last": int(s.lap.max())})
        complete = d.lap.max() >= R and d.lap_time.notna().all()
        out.append({"driver": drv, "team": d.team.iloc[0], "finish_pos": int(pos), "stints": stints,
                    "race_time": float(d.lap_time.sum()) if complete else None})
    return sorted(out, key=lambda x: x["finish_pos"])


def _fill_single_race_circuit(model: dict, full: dict, era: str, circuit: str) -> None:
    """A circuit raced once in an era vanishes from its held-out model. Its base lap time shifts every strategy
    equally, so it comes from the full fit. Its noise level sets the width of the simulated race-time range that
    calibration is scored on, so it must not come from the held-out race: it is the era's pooled level in the
    held-out model instead. Tyre parameters fall back to the pooled era values via compound_params."""
    model["base_lap"].setdefault(era, {})
    model["base_lap"][era].setdefault(circuit, full["base_lap"][era][circuit])
    sds = model["residual_sd"].setdefault(era, {})
    if circuit not in sds:
        known = [v for v in sds.values() if v > 0]
        sds[circuit] = round(float(np.sqrt(np.mean(np.square(known)))), 4) if known else 0.0


AGE_BUCKETS = [("0-5", 0, 5), ("5-10", 5, 10), ("10-15", 10, 15), ("15-20", 15, 20), ("20-30", 20, 30),
               ("30-45", 30, 45), ("45+", 45, np.inf)]

_STATE: dict = {}   # per-process inputs for _evaluate_race (set directly, or by _init_worker in a pool)


def _init_worker(state: dict, nuts_settings: dict) -> None:
    from strategy_engine.model import hierarchy
    hierarchy.SETTINGS.update(nuts_settings)
    _STATE.clear()
    _STATE.update(state)


def _evaluate_race(meta: dict) -> dict:
    """Everything the backtest needs from one held-out race. Runs in the main process or a worker."""
    laps, facts, cache, full, deltas = (_STATE[k] for k in ("laps", "facts", "cache", "full", "deltas"))
    n_boot, n_sims = _STATE["n_boot"], _STATE["n_sims"]
    sk, era, circ = meta["session_key"], meta["era"], meta["circuit"]
    race = laps[laps.session_key == sk]
    if race.drop_reason.eq("wet_race").all() or not race.clean.any():
        return {"excluded": {"season": meta["season"], "round": meta["round"], "circuit": circ,
                             "name": meta["name"], "session_key": sk,
                             "reason": "wet race" if race.drop_reason.eq("wet_race").any() else "no clean laps"}}
    model = fit_model(laps, facts, exclude_session=sk, n_boot=n_boot, cache=cache)
    _fill_single_race_circuit(model, full, era, circ)
    test = deltas[deltas.session_key == sk]
    train = deltas[deltas.session_key != sk]
    out = {"preds": {k: [] for k in ("model", "baseline_mean", "baseline_linear", "lgbm", "actual")}, "ages": [],
           "conf": None, "first_err": None, "pit": []}
    if len(test):
        slopes = _linear_slopes(train)
        m_pred = _model_pred(test, model, facts)
        lin = np.array([slopes.get((e, c), 0.0) * a for e, c, a in zip(test.era, test.compound, test.age_delta)])
        out["preds"] = {"model": m_pred.tolist(), "baseline_mean": [0.0] * len(test),
                        "baseline_linear": lin.tolist(), "lgbm": _STATE["lgbm_preds"][sk],
                        "actual": test.delta.tolist()}
        out["ages"] = test.age_delta.tolist()
        lap_mae = float(np.mean(np.abs(m_pred - test.delta.to_numpy())))
    else:
        lap_mae = None

    rec = optimize(model, facts, era, circ, n=n_sims)["ranked"][0]
    actual = _actual_strategies(race)
    stop_counts = [len(a["stints"]) - 1 for a in actual]
    actual_mode = Counter(stop_counts).most_common(1)[0][0] if stop_counts else None
    firsts = [a["stints"][0]["last"] for a in actual if len(a["stints"]) > 1]
    first_err = abs(rec["pit_laps"][0] - float(np.median(firsts))) if firsts and rec["pit_laps"] else None
    out["first_err"] = first_err
    if actual_mode is not None:
        out["conf"] = (min(actual_mode, 3), min(rec["stops"], 3))

    if not race.track_status.eq("RED").any():
        fit = cache[era]["fits"].get(sk)
        ctx = make_context(model, facts, era, circ, n=n_sims, seed=sk)
        scen = draw_scenarios(ctx, model)
        for a in actual:
            if a["race_time"] is None or fit is None or a["driver"] not in fit.driver_offset:
                continue
            comps = tuple(s["compound"] for s in a["stints"])
            if not set(comps) <= set(DRY) or len(a["stints"]) < 2:
                continue
            ctx.base_lap = fit.driver_offset[a["driver"]]
            pits = tuple(s["last"] for s in a["stints"][:-1])
            sim = simulate(Strategy(comps, pits), ctx, model, scen, react=False).total  # stops already run
            out["pit"].append({"pct": float(np.mean(sim < a["race_time"])),
                               "inside": bool(np.percentile(sim, 10) <= a["race_time"] <= np.percentile(sim, 90))})

    att = _STATE.get("attempts", {}).get(sk)
    if att is not None and len(att):
        from strategy_engine.model.passing import fit_undercut_correction, predict_undercuts
        sw = _STATE.get("swings")
        corr = fit_undercut_correction(sw, exclude_session=sk) if sw is not None else None
        out["undercuts"] = predict_undercuts(att, model, facts, pace=_STATE.get("pre_pace"),
                                             correction=corr).to_dict("records")

    out["race"] = {
        "season": meta["season"], "round": meta["round"], "circuit": circ, "session_key": sk,
        "name": meta["name"], "era": era,
        "recommended": {k: rec[k] for k in ("label", "compounds", "pit_laps", "stops", "mean")},
        "actual_top10": [{k: v for k, v in a.items() if k != "race_time"} for a in actual],
        "actual_stops_mode": actual_mode, "actual_first_stop_median": float(np.median(firsts)) if firsts else None,
        "first_stop_error": first_err, "lap_mae": round(lap_mae, 4) if lap_mae is not None else None,
        "stop_match": actual_mode == rec["stops"]}
    return out


def _by_age(ages, preds) -> list:
    ages, rows = np.asarray(ages, float), []
    act, mod, lin = (np.asarray(preds[k], float) for k in ("actual", "model", "baseline_linear"))
    for name, lo, hi in AGE_BUCKETS:
        m = (ages > lo) & (ages <= hi)
        if m.any():
            rows.append({"bucket": name, "n": int(m.sum()),
                         "model_mae": round(float(np.mean(np.abs(mod[m] - act[m]))), 4),
                         "linear_mae": round(float(np.mean(np.abs(lin[m] - act[m]))), 4),
                         "actual_mean": round(float(act[m].mean()), 4), "model_mean": round(float(mod[m].mean()), 4)})
    return rows


def _undercut_inputs(laps: pd.DataFrame, full: dict):
    """The real undercut attempts of each dry race ({session_key: DataFrame}) and each driver's race pace as it
    stood before each race ({(session_key, driver): s/lap}, from earlier rounds of the season only)."""
    from strategy_engine.model.pace import pre_race_pace, race_paces
    from strategy_engine.model.passing import undercut_attempts
    wet = set(laps.loc[laps.rainfall.astype(bool), "session_key"])
    attempts = {}
    for sk, race in laps.groupby("session_key"):
        if sk not in wet:
            a = undercut_attempts(race)
            if len(a):
                attempts[int(sk)] = a
    pace = {}
    for era, d in laps.groupby("era"):
        paces = race_paces(d, full["fuel_s_per_lap"][era], full["breakpoints"][era],
                           phi=(full.get("noise_ar1") or {}).get(era, 0.6))
        if len(paces):
            pre = pre_race_pace(paces)
            pace.update({(int(k), drv): float(v) for k, drv, v in zip(pre.session_key, pre.driver, pre.pace)})
    return attempts, pace


def run_backtest(laps: pd.DataFrame, facts: dict, allocations: Optional[pd.DataFrame] = None, n_boot: int = 30,
                 n_sims: int = 500, lgbm_trees: int = 300, workers: int = 1) -> dict:
    """workers > 1 evaluates held-out races in parallel processes (same results, in race order)."""
    cache: dict = {}
    full = fit_model(laps, facts, n_boot=n_boot, cache=cache)
    deltas = stint_deltas(laps, full["fuel_s_per_lap"])
    races = laps.drop_duplicates("session_key").sort_values(["season", "round"])
    # LightGBM baseline per held-out race, in this process: it does not depend on the tyre model, and
    # LightGBM stalls inside spawned worker processes.
    lgbm_preds = {int(sk): lgbm.fit_predict(deltas[deltas.session_key != sk], test, lgbm_trees).tolist()
                  for sk, test in deltas.groupby("session_key")}
    attempts, pre_pace = _undercut_inputs(laps, full)
    from strategy_engine.model.passing import undercut_swings
    # the undercut correction is refitted without each race; the swings it is fitted on use the full tyre model
    swings = (pd.concat([undercut_swings(a, full, facts) for a in attempts.values()], ignore_index=True)
              if attempts else None)
    state = dict(laps=laps, facts=facts, cache=cache, full=full, deltas=deltas, n_boot=n_boot, n_sims=n_sims,
                 lgbm_preds=lgbm_preds, attempts=attempts, pre_pace=pre_pace, swings=swings)
    metas = [{"session_key": int(m.session_key), "era": m.era, "circuit": m.circuit, "season": int(m.season),
              "round": int(m["round"]), "name": m.get("circuit_name", m.circuit)} for _, m in races.iterrows()]
    if workers > 1:
        import multiprocessing
        import os
        from concurrent.futures import ProcessPoolExecutor
        from strategy_engine.model import hierarchy
        # One thread per worker: XLA, BLAS and OpenMP pools in every worker would otherwise contend for
        # the same cores and run slower than a single process. Spawned workers inherit this environment.
        os.environ.update(XLA_FLAGS="--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1",
                          OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
        # A fresh pool every few races per worker bounds anything a worker accumulates across folds (this is how
        # the JAX compiled-code leak, now fixed in fit_hierarchy, first showed up). max_tasks_per_child can deadlock.
        batch, outs = 4 * workers, []
        for i in range(0, len(metas), batch):
            with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"),
                                     initializer=_init_worker, initargs=(state, dict(hierarchy.SETTINGS))) as pool:
                outs += list(pool.map(_evaluate_race, metas[i:i + batch]))
    else:
        _STATE.clear()
        _STATE.update(state)
        try:
            outs = [_evaluate_race(m) for m in metas]
        finally:
            _STATE.clear()

    per_race, excluded, ages, conf, window_err, pit, undercuts = [], [], [], Counter(), [], [], []
    preds = {k: [] for k in ("model", "baseline_mean", "baseline_linear", "lgbm", "actual")}
    for o in outs:
        if "excluded" in o:
            excluded.append(o["excluded"])
            continue
        per_race.append(o["race"])
        for k in preds:
            preds[k] += o["preds"][k]
        ages += o["ages"]
        if o["conf"] is not None:
            conf[o["conf"]] += 1
        if o["first_err"] is not None:
            window_err.append(o["first_err"])
        pit += o["pit"]
        undercuts += o.get("undercuts", [])

    labels = [1, 2, 3]
    confusion = [[conf[(a, r)] for r in labels] for a in labels]
    n_conf = sum(map(sum, confusion))
    lap_delta = {k: _err(preds[k], preds["actual"]) for k in ("model", "baseline_mean", "baseline_linear", "lgbm")} \
        if preds["actual"] else {}
    calib_n = len(pit)
    hist = np.bincount([min(int(p["pct"] * 10), 9) for p in pit], minlength=10).tolist() if pit else [0] * 10
    result = {
        "lap_delta": lap_delta,
        "lap_delta_by_age": _by_age(ages, preds) if preds["actual"] else [],
        "stop_count": {"labels": labels, "confusion": confusion,
                       "accuracy": round(sum(confusion[i][i] for i in range(3)) / n_conf, 4) if n_conf else None},
        "pit_window": {"mae_laps": round(float(np.mean(window_err)), 2) if window_err else None,
                       "median_laps": round(float(np.median(window_err)), 2) if window_err else None},
        "calibration": {"inside_p10_p90": round(sum(p["inside"] for p in pit) / calib_n, 4) if calib_n else None,
                        "n": calib_n, "pit_hist": hist},
        "model_terms": {"management": full.get("management", {}), "noise_ar1": full.get("noise_ar1", {}),
                        "hierarchy": full.get("hierarchy", {})},
        "per_race": per_race, "excluded": excluded,
        "undercut_check": _undercut_check(undercuts),
    }
    result["limitations"] = limitations(result)
    return result


def _undercut_check(rows: list) -> dict:
    """Real undercuts predicted with the tyre model refitted without their race, and each car at its pre-race
    pace forecast where both cars have one (equal pace otherwise)."""
    from strategy_engine.model.passing import score_undercuts
    df = pd.DataFrame(rows, columns=["session_key", "p", "y", "cover", "pace_known"])
    out = {**score_undercuts(df), "held_out": True}
    known = df[df.pace_known.astype(bool)]
    if len(known):
        out["pace_known"] = score_undercuts(known)
    return out


def limitations(r: dict) -> list:
    out = []
    n_ex = len(r["excluded"])
    n_all = n_ex + len(r["per_race"])
    if n_ex:
        out.append(f"{n_ex} of {n_all} races were excluded from fitting and evaluation (wet running or no clean laps).")
    miss = [p for p in r["per_race"] if p["actual_stops_mode"] is not None and not p["stop_match"]]
    if miss:
        names = ", ".join(f"{p['season']} {p['name']}" for p in miss[:8])
        out.append(f"The recommended stop count differed from what most top-10 finishers did in {len(miss)} races "
                   f"(e.g. {names}).")
    ld = r.get("lap_delta") or {}
    if ld and ld["lgbm"]["mae"] < ld["model"]["mae"]:
        out.append(f"The LightGBM challenger predicts within-stint lap-time change more accurately "
                   f"(MAE {ld['lgbm']['mae']:.3f} s vs {ld['model']['mae']:.3f} s), but it has no explicit tyre "
                   f"curve, so the Bayesian tyre model is used for simulation.")
    for key, name in (("baseline_mean", "no-change baseline"), ("baseline_linear", "linear baseline")):
        if ld and ld[key]["mae"] <= ld["model"]["mae"]:
            out.append(f"The Bayesian tyre model does not beat the {name} on held-out lap-time change "
                       f"(MAE {ld['model']['mae']:.3f} s vs {ld[key]['mae']:.3f} s): within-stint change is small "
                       f"next to lap-to-lap noise.")
    worst = max((b for b in r.get("lap_delta_by_age") or [] if b["n"] >= 1000),
                key=lambda b: b["model_mean"] - b["actual_mean"], default=None)
    if worst and worst["model_mean"] - worst["actual_mean"] > 0.2:
        out.append(f"Long stints wear less than the model expects: {worst['bucket']} laps into a stint it predicts "
                   f"{worst['model_mean']:.2f} s of wear against {worst['actual_mean']:.2f} s measured. That fits drivers "
                   f"saving tyres on long stints, or teams only running long stints on tyres that are lasting. The "
                   f"model's tyre-saving term (wear slows the longer a stint is planned) narrows the gap but does not "
                   f"close it.")
    cal = r.get("calibration") or {}
    if cal.get("n") and cal["inside_p10_p90"] < 0.75:
        out.append(f"The simulated race-time range is too narrow: {cal['inside_p10_p90']:.0%} of actual race times "
                   f"fell inside p10-p90, where a calibrated model would hold 80%.")
    elif cal.get("n") and cal["inside_p10_p90"] > 0.85:
        out.append(f"The simulated race-time range is slightly too wide: {cal['inside_p10_p90']:.1%} of actual race "
                   f"times fell inside p10-p90, where a calibrated model would hold 80% (target band 75-85%).")
    hist = cal.get("pit_hist")
    if hist and sum(hist):
        upper = sum(hist[len(hist) // 2:]) / sum(hist)
        if upper > 0.55:
            out.append(f"Real race times were slower than the simulated median for {upper:.0%} of drivers, so the "
                       f"simulator is slightly optimistic about race pace.")
    tested = [c for era in (r.get("cliffs") or {}).values() for c in era]
    if tested and not any(c["kept"] for c in tested):
        out.append("No tyre's cliff predicts held-out wear clearly better than steady wear, but the cliffs are kept: "
                   "without them the simulator calls most two-stop races one-stop and its pit laps are about 4.5 laps "
                   "further from the real ones.")
    out.append("The fuel effect and where each tyre's cliff falls are settled once per era on all races, "
               "so held-out races share those with training (mild optimism).")
    out.append("Safety-car timing is random in the simulation; real teams react to the actual safety car, which "
               "explains many stop-count mismatches.")
    return out
