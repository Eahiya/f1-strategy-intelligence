"""A whole field on track: your plan against the other cars, with traffic.

Every car gets its free-air lap times from the tyre model (`lap_times`): its own plan, which reacts to its tyres
and safety cars as in the single-car simulation, its own pace and its own lap noise; all cars share the track's
tyre draw and safety cars. Then the laps are run in order. A car that would finish a lap closer than HELD_S
behind the car ahead on the road tries to pass, with the circuit's passing odds for its pace advantage and the
gap (the advantage from expected pace, without lap noise, as the odds were fitted); if it fails it is
held HELD_S behind. Nobody passes under a safety car or VSC. A car on its in-lap is in the
pit lane: it neither holds anyone up nor is held up. Behind a safety car the queue closes up to SC_GAP_S (a VSC
keeps the gaps). Lap 1 starts from grid slots GRID_GAP_S apart; first-lap place changes are not modelled.
"""
from typing import List, Optional, Sequence

import numpy as np
import pandas as pd

from strategy_engine.sim.simulator import (Scenarios, SimContext, Strategy, ar1_noise, draw_scenarios, lap_times)
from strategy_engine.sim.undercut import HELD_S, Passing

GRID_GAP_S = 0.25
SC_GAP_S = 1.0       # behind a safety car the queue closes up to about this gap


def _free_times(ctx: SimContext, sc: Scenarios, plans: Sequence[Strategy], paces, rng):
    """(cars, n, R) free-air lap times, the same without lap noise (the pace a car is expected to have, which
    is what the passing odds were fitted on) and (cars, n, R) bool in-lap flags."""
    R = ctx.race_laps
    times, expected, pits = [], [], []
    for plan, pace in zip(plans, paces):
        noise = ar1_noise(rng.standard_normal((ctx.n, R)), ctx.ar1)
        t, P = lap_times(plan, ctx, Scenarios(param_idx=sc.param_idx, sc=sc.sc, vsc=sc.vsc, noise=noise))
        inlap = np.zeros((ctx.n, R), bool)
        if P is not None and P.size:
            np.put_along_axis(inlap, P - 1, True, axis=1)
        times.append(t + pace)
        expected.append(t + pace - ctx.resid_sd * np.where(sc.sc, ctx.sc_factor, np.where(sc.vsc, ctx.vsc_factor, 1.0))
                        * noise)
        pits.append(inlap)
    return np.stack(times), np.stack(expected), np.stack(pits)


def field_race(ctx: SimContext, you: Strategy, you_pace: float, field_pace, plans: List[Strategy], start: int,
               passing: Passing, seed: int = 0, keep_times: bool = False,
               scenarios: Optional[Scenarios] = None) -> dict:
    """Your finishing place and the time traffic costs you, from grid slot `start` (1 = pole).

    field_pace: s/lap for each other car (against the same reference as you_pace); plans: each one's plan. The
    other cars fill the grid in pace order, quickest first, around you."""
    field_pace = np.asarray(field_pace, float)
    if len(plans) != len(field_pace):
        raise ValueError("one plan per car")
    C = len(field_pace) + 1
    if not 1 <= start <= C:
        raise ValueError(f"start must be between 1 and {C}")
    R, n = ctx.race_laps, ctx.n
    rng = np.random.default_rng(seed)
    sc = scenarios if scenarios is not None else draw_scenarios(ctx, {})
    others = np.argsort(field_pace, kind="stable")
    grid = list(others[:start - 1] + 1) + [0] + list(others[start - 1:] + 1)       # car 0 is you
    paces = np.concatenate([[you_pace], field_pace])
    free, expect, inlap = _free_times(ctx, sc, [you] + list(plans), paces, rng)    # (C, n, R)
    neutral = sc.sc | sc.vsc                                                         # (n, R)
    held = np.zeros(n)                                                               # your time lost behind cars

    slot = np.empty(C)
    slot[grid] = np.arange(C) * GRID_GAP_S
    cum = np.tile(slot[:, None], (1, n))                                             # (C, n) time at the line
    rows = np.arange(n)
    hist = np.empty((C, n, R)) if keep_times else None
    for lap in range(R):
        order = np.argsort(cum, axis=0, kind="stable")                              # (C, n) road order
        front = np.full(n, -np.inf)                                                  # last car home so far
        front_car = np.zeros(n, int)
        new = np.empty_like(cum)
        for j in range(C):
            car = order[j]
            t = free[car, rows, lap]
            a = cum[car, rows] + t
            pit = inlap[car, rows, lap]
            close = (a < front + HELD_S) & ~pit & np.isfinite(front)
            adv = expect[front_car, rows, lap] - expect[car, rows, lap]
            gap = np.maximum(cum[car, rows] - cum[front_car, rows], 0.0)
            p = np.where(neutral[:, lap], 0.0, passing.chance(adv, gap))
            passed = rng.random(n) < p
            free_a = a
            a = np.where(close & ~passed, front + HELD_S, a)
            # behind a safety car the queue closes up (a VSC keeps the gaps)
            bunch = sc.sc[:, lap] & ~pit & np.isfinite(front) & (a > front + SC_GAP_S)
            a = np.where(bunch, front + SC_GAP_S, a)
            held += np.where(car == 0, np.maximum(a - free_a, 0.0), 0.0)
            new[car, rows] = a
            later = (a > front) & ~pit
            front_car = np.where(later, car, front_car)
            front = np.where(later, a, front)
        cum = new
        if keep_times:
            hist[:, :, lap] = cum
    loss = held
    place = 1 + (cum < cum[0][None, :]).sum(axis=0)
    share = {str(k): round(float((place == k).mean()), 4) for k in range(1, C + 1) if (place == k).any()}
    out = {"position": {"mean": round(float(place.mean()), 3), "p10": float(np.percentile(place, 10)),
                        "p50": float(np.percentile(place, 50)), "p90": float(np.percentile(place, 90)),
                        "share": share},
           "traffic_loss_s": {"mean": round(float(loss.mean()), 3), "p10": round(float(np.percentile(loss, 10)), 3),
                              "p90": round(float(np.percentile(loss, 90)), 3)},
           "time_s": round(float((cum[0] - slot[0]).mean()), 3),
           "cars": C}
    if keep_times:
        out["_cum"] = np.transpose(hist, (1, 0, 2))
    return out


def traffic_ranking(ctx: SimContext, plans: List[Strategy], you_pace: float, field_pace, field_plans: List[Strategy],
                    passing: Passing, start: Optional[int] = None, seed: int = 0) -> List[dict]:
    """The plans raced in turn against the same field and the same simulated races, best finishing place first
    (then race time). start defaults to the middle of the grid."""
    C = len(field_plans) + 1
    start = start or (C + 1) // 2
    out = []
    for plan in plans:
        r = field_race(ctx, plan, you_pace, field_pace, field_plans, start, passing, seed=seed)
        out.append({"plan": plan, "position": r["position"], "traffic_loss_s": r["traffic_loss_s"],
                    "time_s": r["time_s"]})
    return sorted(out, key=lambda x: (x["position"]["mean"], x["time_s"]))


def real_plans(laps: pd.DataFrame, era: str, circuit: str) -> List[Strategy]:
    """Each classified finisher's plan (compounds, in-laps) in the latest dry race at this circuit."""
    d = laps[(laps.era == era) & (laps.circuit == circuit)]
    if "rainfall" in d:
        wet = d.groupby("session_key").rainfall.transform("any")
        d = d[~wet.astype(bool)]
    if d.empty:
        return []
    d = d[d.session_key == d.session_key.max()].sort_values(["driver", "lap"])
    out = []
    for _, g in sorted(d.groupby("driver"), key=lambda x: x[1].finish_pos.iloc[0]):
        if g.lap.max() < g.race_laps.iloc[0] - 1:
            continue                                 # did not finish
        stints = g.groupby("stint", sort=True)
        comps = tuple(stints.compound.first())
        pits = tuple(int(x) for x in stints.lap.max().iloc[:-1])
        if len(comps) >= 2 and all(c in ("SOFT", "MEDIUM", "HARD") for c in comps):
            out.append(Strategy(comps, pits))
    return out
