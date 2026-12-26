"""Strategy enumeration, legality and Monte Carlo ranking."""
import itertools
from typing import List, Optional

import numpy as np

from strategy_engine.config import DRY_COMPOUNDS
from strategy_engine.sim.explain import explain, explanation_facts
from strategy_engine.sim.simulator import Strategy, draw_scenarios, make_context, simulate, wear_multiplier

COARSE_N = 300
KEEP_DET = 40       # deterministic pre-screen survivors per stop count
KEEP_COARSE = 8     # coarse Monte Carlo survivors per stop count
TOP = 10
BINS = 40


def allowed_compounds(fc: dict, available=None) -> List[str]:
    alloc = fc.get("allocation")
    labels = [c for c in DRY_COMPOUNDS if (alloc is None or c in alloc) and c in fc["max_stint"]
              and (available is None or c in available)]
    return labels


def is_legal(s: Strategy, fc: dict, race_laps: int, available=None) -> Optional[str]:
    allowed = allowed_compounds(fc, available)
    if len(s.compounds) != len(s.pit_laps) + 1:
        return "need one more compound than pit stops"
    if len(set(s.compounds)) < 2:
        return "at least two different dry compounds must be used"
    for comp, a, b in s.stints(race_laps):
        if comp not in allowed:
            return f"{comp} is not available at this circuit"
        length = b - a + 1
        if length < fc["min_stint"]:
            return f"{comp} stint of {length} laps is shorter than the minimum {fc['min_stint']}"
        if length > fc["max_stint"][comp]:
            return f"{comp} stint of {length} laps exceeds the longest observed ({fc['max_stint'][comp]})"
    return None


def enumerate_strategies(fc: dict, race_laps: int, max_stops: int = 3, step: int = 2,
                         available=None) -> List[Strategy]:
    allowed = allowed_compounds(fc, available)
    lo = fc["min_stint"]
    out: List[Strategy] = []
    for stops in range(1, max_stops + 1):
        for seq in itertools.product(allowed, repeat=stops + 1):
            if len(set(seq)) < 2:
                continue
            hi = [fc["max_stint"][c] for c in seq]

            def rec(i, start, pits):
                if i == stops:
                    last = race_laps - start + 1
                    if lo <= last <= hi[i]:
                        out.append(Strategy(seq, tuple(pits)))
                    return
                for length in range(lo, hi[i] + 1):
                    pit = start + length - 1
                    if pit % step:
                        continue
                    remaining = race_laps - pit
                    if remaining < lo * (stops - i) or remaining > sum(hi[i + 1:]):
                        continue
                    rec(i + 1, pit + 1, pits + [pit])
            rec(0, 1, [])
    return out


def _stint_cost_tables(ctx, race_laps):
    tables = {}
    for c, p in ctx.params.items():
        age = np.arange(race_laps, dtype=float)
        wear = np.concatenate([[0.0], np.cumsum(p["b1"] * age + p["b2"] * np.maximum(0.0, age - p["breakpoint"]))])
        L = np.arange(race_laps + 1)
        # cost of a stint of length L = tables[c][L]; managed wear depends on the planned length
        tables[c] = p["offset"] * L + wear * wear_multiplier(L, ctx.management)
    return tables


def _det_score(s: Strategy, tables, pit_loss, race_laps, start_s=None):
    return (sum(tables[c][b - a + 1] for c, a, b in s.stints(race_laps)) + pit_loss * s.stops
            + (start_s or {}).get(s.compounds[0], 0.0))


def _neighbours(s: Strategy, fc, race_laps, available=None):
    out = []
    for i in range(s.stops):
        for d in (-2, -1, 1, 2):
            pits = list(s.pit_laps)
            pits[i] += d
            cand = Strategy(s.compounds, tuple(pits))
            if pits == sorted(pits) and is_legal(cand, fc, race_laps, available) is None:
                out.append(cand)
    return out


def ranked_entry(s: Strategy, res, best_mean=None, edges=None):
    t = res.total
    entry = {"label": s.label(), "compounds": list(s.compounds), "pit_laps": list(s.pit_laps), "stops": s.stops,
             "mean": round(float(t.mean()), 3), "p10": round(float(np.percentile(t, 10)), 3),
             "p50": round(float(np.percentile(t, 50)), 3), "p90": round(float(np.percentile(t, 90)), 3),
             "lap_mean": [round(float(x), 3) for x in res.lap_mean]}
    if best_mean is not None:
        entry["gap_to_best"] = round(float(t.mean() - best_mean), 3)
    if edges is not None:
        entry["histogram"] = {"edges": [round(float(e), 3) for e in edges],
                              "counts": np.histogram(t, bins=edges)[0].tolist()}
    return entry


def optimize(model, facts, era, circuit, sc_override=None, pit_loss_override=None, seed=0, n=2000) -> dict:
    fc = facts[era][circuit]
    ctx = make_context(model, facts, era, circuit, n=n, seed=seed, sc_override=sc_override,
                       pit_loss_override=pit_loss_override)
    R = ctx.race_laps
    cands = enumerate_strategies(fc, R, available=ctx.params)
    tables = _stint_cost_tables(ctx, R)
    by_stops = {}
    for s in cands:
        by_stops.setdefault(s.stops, []).append((_det_score(s, tables, ctx.pit_loss_s, R, ctx.start_s), s))

    coarse_ctx = make_context(model, facts, era, circuit, n=min(COARSE_N, n), seed=seed,
                              sc_override=sc_override, pit_loss_override=pit_loss_override)
    coarse_sc = draw_scenarios(coarse_ctx, model)
    survivors = []
    for stops, scored in by_stops.items():
        scored.sort(key=lambda x: x[0])
        top = [s for _, s in scored[:KEEP_DET]]
        means = [(simulate(s, coarse_ctx, model, coarse_sc).total.mean(), s) for s in top]
        means.sort(key=lambda x: x[0])
        survivors += [s for _, s in means[:KEEP_COARSE]]

    sc = draw_scenarios(ctx, model)
    evaluated = {}
    for s in survivors:
        for cand in [s] + _neighbours(s, fc, R, ctx.params):
            if cand not in evaluated:
                evaluated[cand] = simulate(cand, ctx, model, sc)
    best_per_plan = {}
    for s, res in evaluated.items():
        k = (s.stops, s.compounds)
        if k not in best_per_plan or res.total.mean() < best_per_plan[k][1].total.mean():
            best_per_plan[k] = (s, res)
    ranked = sorted(best_per_plan.values(), key=lambda x: x[1].total.mean())[:TOP]
    best_mean = ranked[0][1].total.mean()
    allt = np.concatenate([r.total for _, r in ranked[:3]])
    edges = np.linspace(allt.min(), allt.max(), BINS + 1) if allt.max() > allt.min() else \
        np.linspace(allt.min() - 1, allt.max() + 1, BINS + 1)
    entries = []
    for i, (s, res) in enumerate(ranked):
        e = ranked_entry(s, res, best_mean, edges)
        e["win_prob_vs_next"] = (round(float((res.total < ranked[i + 1][1].total).mean()), 4)
                                 if i + 1 < len(ranked) else None)
        entries.append(e)
    result = {"era": era, "circuit": circuit, "race_laps": R, "n_simulations": n,
              "inputs": {"pit_loss_s": round(ctx.pit_loss_s, 3), "pit_loss_sc_s": round(ctx.pit_loss_sc_s, 3),
                         "pit_loss_sc_later_s": round(ctx.pit_loss_sc_later_s, 3),
                         "sc_per_race": round(ctx.sc_per_race, 3), "sc_measured": sc_override is None,
                         "deg": {c: {k: p[k] for k in ("offset", "b1", "b2", "breakpoint")}
                                 for c, p in ctx.params.items() if c in allowed_compounds(fc, ctx.params)}},
              "ranked": entries}
    result["explanation_facts"] = explanation_facts(result)
    result["explanation"] = explain(result)
    return result
