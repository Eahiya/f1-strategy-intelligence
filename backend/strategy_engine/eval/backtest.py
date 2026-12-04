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
    """A circuit raced once in an era vanishes from its held-out model. Its base lap time and noise level shift
    every strategy equally (they don't change which strategy wins), so take them from the full fit; tyre
    parameters fall back to the pooled era values via compound_params."""
    for k in ("base_lap", "residual_sd"):
        model[k].setdefault(era, {})
        if circuit not in model[k][era]:
            model[k][era][circuit] = full[k][era][circuit]


def run_backtest(laps: pd.DataFrame, facts: dict, allocations: Optional[pd.DataFrame] = None, n_boot: int = 30,
                 n_sims: int = 500, lgbm_trees: int = 300) -> dict:
    cache: dict = {}
    full = fit_model(laps, facts, n_boot=n_boot, cache=cache)
    fuel = full["fuel_s_per_lap"]
    deltas = stint_deltas(laps, fuel)
    all_slopes_cache = {}

    per_race, preds, excluded = [], {"model": [], "baseline_mean": [], "baseline_linear": [], "lgbm": [],
                                     "actual": []}, []
    conf = Counter()
    window_err, calib_in, calib_n = [], 0, 0
    races = laps.drop_duplicates("session_key").sort_values(["season", "round"])
    for _, meta in races.iterrows():
        sk, era, circ = int(meta.session_key), meta.era, meta.circuit
        race = laps[laps.session_key == sk]
        if race.drop_reason.eq("wet_race").all() or not race.clean.any():
            excluded.append({"season": int(meta.season), "round": int(meta["round"]), "circuit": circ,
                             "name": meta.get("circuit_name", circ), "session_key": sk,
                             "reason": "wet race" if race.drop_reason.eq("wet_race").any() else "no clean laps"})
            continue
        model = fit_model(laps, facts, exclude_session=sk, n_boot=n_boot, cache=cache)
        _fill_single_race_circuit(model, full, era, circ)
        test = deltas[deltas.session_key == sk]
        train = deltas[deltas.session_key != sk]
        if len(test):
            slopes = _linear_slopes(train)
            m_pred = _model_pred(test, model, facts)
            lin = np.array([slopes.get((e, c), 0.0) * a for e, c, a in zip(test.era, test.compound, test.age_delta)])
            preds["model"] += m_pred.tolist()
            preds["baseline_mean"] += [0.0] * len(test)
            preds["baseline_linear"] += lin.tolist()
            preds["lgbm"] += lgbm.fit_predict(train, test, lgbm_trees).tolist()
            preds["actual"] += test.delta.tolist()
            lap_mae = float(np.mean(np.abs(m_pred - test.delta.to_numpy())))
        else:
            lap_mae = None

        rec = optimize(model, facts, era, circ, n=n_sims)["ranked"][0]
        actual = _actual_strategies(race)
        stop_counts = [len(a["stints"]) - 1 for a in actual]
        actual_mode = Counter(stop_counts).most_common(1)[0][0] if stop_counts else None
        firsts = [a["stints"][0]["last"] for a in actual if len(a["stints"]) > 1]
        first_err = abs(rec["pit_laps"][0] - float(np.median(firsts))) if firsts and rec["pit_laps"] else None
        if first_err is not None:
            window_err.append(first_err)
        if actual_mode is not None:
            conf[(min(actual_mode, 3), min(rec["stops"], 3))] += 1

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
                sim = simulate(Strategy(comps, pits), ctx, model, scen).total
                calib_n += 1
                calib_in += int(np.percentile(sim, 10) <= a["race_time"] <= np.percentile(sim, 90))

        per_race.append({
            "season": int(meta.season), "round": int(meta["round"]), "circuit": circ, "session_key": sk,
            "name": meta.get("circuit_name", circ), "era": era,
            "recommended": {k: rec[k] for k in ("label", "compounds", "pit_laps", "stops", "mean")},
            "actual_top10": [{k: v for k, v in a.items() if k != "race_time"} for a in actual],
            "actual_stops_mode": actual_mode, "actual_first_stop_median": float(np.median(firsts)) if firsts else None,
            "first_stop_error": first_err, "lap_mae": round(lap_mae, 4) if lap_mae is not None else None,
            "stop_match": actual_mode == rec["stops"]})

    labels = [1, 2, 3]
    confusion = [[conf[(a, r)] for r in labels] for a in labels]
    n_conf = sum(map(sum, confusion))
    lap_delta = {k: _err(preds[k], preds["actual"]) for k in ("model", "baseline_mean", "baseline_linear", "lgbm")} \
        if preds["actual"] else {}
    result = {
        "lap_delta": lap_delta,
        "stop_count": {"labels": labels, "confusion": confusion,
                       "accuracy": round(sum(confusion[i][i] for i in range(3)) / n_conf, 4) if n_conf else None},
        "pit_window": {"mae_laps": round(float(np.mean(window_err)), 2) if window_err else None,
                       "median_laps": round(float(np.median(window_err)), 2) if window_err else None},
        "calibration": {"inside_p10_p90": round(calib_in / calib_n, 4) if calib_n else None, "n": calib_n},
        "per_race": per_race, "excluded": excluded,
    }
    result["limitations"] = limitations(result)
    return result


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
                   f"curve, so the parametric model is used for simulation.")
    for key, name in (("baseline_mean", "no-change baseline"), ("baseline_linear", "linear baseline")):
        if ld and ld[key]["mae"] <= ld["model"]["mae"]:
            out.append(f"The parametric tyre model does not beat the {name} on held-out lap-time change "
                       f"(MAE {ld['model']['mae']:.3f} s vs {ld[key]['mae']:.3f} s): within-stint change is small "
                       f"next to lap-to-lap noise, and long stints flatten out more than a fitted curve expects.")
    cal = r.get("calibration") or {}
    if cal.get("n") and cal["inside_p10_p90"] < 0.75:
        out.append(f"The simulated race-time range is too narrow: {cal['inside_p10_p90']:.0%} of actual race times "
                   f"fell inside p10-p90, where a calibrated model would hold 80%.")
    out.append("Fuel effect and cliff breakpoints are estimated once per era on all races, so held-out races "
               "share those two quantities with training (mild optimism).")
    out.append("Safety-car timing is random in the simulation; real teams react to the actual safety car, which "
               "explains many stop-count mismatches.")
    return out
