"""Track position: how hard each circuit makes passing, and real undercut attempts to test against.

Every car's running order is rebuilt from its cumulative lap times (the replay's filled timing). Each green lap
on which a car starts within ATTACK_S of the car ahead is a chance to pass; it passed if it was ahead a lap
later. The chance per lap is logistic in the follower's expected pace advantage on that lap (driver pace,
compound and tyre age, from the race's own tyre fit) and the gap, with an intercept per circuit pooled towards
the era's average, so a circuit with few close laps borrows from the rest.
"""
from typing import Callable, Dict, Optional

import numpy as np
import pandas as pd

from strategy_engine.data.trace import IncompleteTiming, race_trace
from strategy_engine.model.degradation import _clean
from strategy_engine.model.linear import fit_race
from strategy_engine.sim.undercut import ATTACK_S

UNDERCUT_GAP_S = 3.0      # an attempt starts with the car behind within this of the car ahead
COVER_LAPS = 3            # the car ahead stops within this many laps of the car behind
CIRCUIT_SD = 1.0          # prior spread of circuit intercepts around the era's average (log-odds)
NEED_GAP_S, NEED_LAPS, NEED_CHANCE = 0.5, 5, 0.5   # "needs X s/lap": an even chance of a pass within 5 laps at 0.5 s


def _race_table(race: pd.DataFrame):
    """(cumulative time at the end of each lap per driver, set of (driver, lap) in- and out-laps, green laps)."""
    try:
        tr = race_trace(race, pit_loss_s=20.0)
    except IncompleteTiming:
        return None
    cum = {d["driver"]: np.cumsum(d["lap_times"]) for d in tr["drivers"] if not d["retired"] or d["lap_times"]}
    pit = set()
    for _, r in race[race.pit_in.astype(bool) | race.pit_out.astype(bool)].iterrows():
        pit.add((r.driver, int(r.lap)))
    for _, r in race[race.pit_in.astype(bool)].iterrows():
        pit.add((r.driver, int(r.lap) + 1))
    status = race.groupby("lap").track_status.agg(lambda s: s.value_counts().idxmax())
    green = {int(k) for k, v in status.items() if v == "GREEN"}
    return cum, pit, green


def race_advantage(race: pd.DataFrame, fuel: float, bps: Dict[str, int]) -> Optional[Callable]:
    """f(leader, follower, lap): how much quicker the follower should be on that lap, s, from the race's own
    tyre fit. None when the fit cannot separate compounds."""
    clean = _clean(race)
    if clean.driver.nunique() < 2:
        return None
    fit = fit_race(clean, fuel, bps)
    if any(p.get("offset_valid") is False for p in fit.params.values()):
        return None
    tyre = race.set_index(["driver", "lap"])[["compound", "tire_age"]]

    def expected(drv, lap):
        if drv not in fit.driver_offset or (drv, lap) not in tyre.index:
            return None
        c, age = tyre.loc[(drv, lap)]
        p = fit.params.get(c)
        if p is None:
            return None
        bp = bps.get(p["key"], 1e9)
        return fit.driver_offset[drv] + p["offset"] + p["b1"] * age + p["b2"] * max(0.0, age - bp)

    def advantage(leader, follower, lap):
        a, b = expected(leader, lap), expected(follower, lap)
        return None if a is None or b is None else float(a - b)
    return advantage


def close_pairs(race: pd.DataFrame, advantage: Callable) -> pd.DataFrame:
    """Every green lap a car starts within ATTACK_S of the car ahead: gap, expected advantage on the next lap,
    and whether it was ahead at the end of it. Laps into or out of the pits, and neutralised laps, are left out."""
    t = _race_table(race)
    cols = ["session_key", "circuit", "era", "lap", "leader", "follower", "gap", "advantage", "passed"]
    if t is None:
        return pd.DataFrame(columns=cols)
    cum, pit, green = t
    first = race.iloc[0]
    rows = []
    R = max(len(c) for c in cum.values())
    for k in range(1, R):
        if k not in green or k + 1 not in green:
            continue
        on = sorted((c[k - 1], d) for d, c in cum.items() if len(c) > k)
        for (tl, lead), (tf, fol) in zip(on, on[1:]):
            g = tf - tl
            if g >= ATTACK_S or {(lead, k), (lead, k + 1), (fol, k), (fol, k + 1)} & pit:
                continue
            adv = advantage(lead, fol, k + 1)
            if adv is None:
                continue
            rows.append(dict(session_key=int(first.session_key), circuit=first.circuit, era=first.era, lap=k,
                             leader=lead, follower=fol, gap=float(g), advantage=adv,
                             passed=bool(cum[fol][k] < cum[lead][k])))
    return pd.DataFrame(rows, columns=cols)


def undercut_attempts(race: pd.DataFrame) -> pd.DataFrame:
    """Each time a car within UNDERCUT_GAP_S of the car ahead stopped first and the car ahead stopped within
    COVER_LAPS laps, all under green: the gap before, both cars' tyres, and whether the car that stopped first
    was ahead once both had been out a lap."""
    cols = ["session_key", "season", "round", "circuit", "era", "attacker", "defender", "gap", "lap",
            "attacker_pit", "defender_pit", "attacker_compound", "attacker_age", "attacker_next",
            "defender_compound", "defender_age", "defender_next", "attacker_ahead"]
    t = _race_table(race)
    if t is None:
        return pd.DataFrame(columns=cols)
    cum, _, green = t
    stops = race[race.pit_in.astype(bool)].groupby("driver").lap.apply(lambda s: sorted(int(x) for x in s))
    tyre = race.set_index(["driver", "lap"])[["compound", "tire_age"]]
    first = race.iloc[0]
    rows = []
    for att, laps in stops.items():
        for k in laps:
            if k < 3 or att not in cum or len(cum[att]) < k:
                continue
            on = sorted((c[k - 2], d) for d, c in cum.items() if len(c) > k - 1)
            names = [d for _, d in on]
            if att not in names or names.index(att) == 0:
                continue
            dfd = names[names.index(att) - 1]
            gap = float(cum[att][k - 2] - cum[dfd][k - 2])
            d_next = [x for x in stops.get(dfd, []) if x >= k]
            if gap >= UNDERCUT_GAP_S or not d_next or not (k < d_next[0] <= k + COVER_LAPS):
                continue
            j = d_next[0]
            if any(x for x in laps if k < x <= j + 1) or not all(x in green for x in range(k - 1, j + 2)):
                continue
            if len(cum[att]) < j + 1 or len(cum[dfd]) < j + 1:
                continue
            try:
                ac, aa = tyre.loc[(att, k)]
                an = tyre.loc[(att, k + 1)].compound
                dc, da = tyre.loc[(dfd, k)]
                dn = tyre.loc[(dfd, j + 1)].compound
            except KeyError:
                continue
            rows.append(dict(session_key=int(first.session_key), season=int(first.season), round=int(first["round"]),
                             circuit=first.circuit, era=first.era, attacker=att, defender=dfd, gap=gap, lap=k,
                             attacker_pit=k, defender_pit=j, attacker_compound=ac, attacker_age=int(aa),
                             attacker_next=an, defender_compound=dc, defender_age=int(da), defender_next=dn,
                             attacker_ahead=bool(cum[att][j] < cum[dfd][j])))
    return pd.DataFrame(rows, columns=cols)


def _logistic(X, y, prior_prec, iters=50):
    """Penalised logistic regression by Newton's method; prior_prec: per-column ridge precision."""
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ w)))
        g = X.T @ (y - p) - prior_prec * w
        H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(prior_prec)
        step = np.linalg.solve(H, g)
        w += step
        if np.abs(step).max() < 1e-8:
            break
    return w


def fit_passing(events: pd.DataFrame, circuit_sd: float = CIRCUIT_SD) -> dict:
    """Logit(pass) = era intercept + circuit deviation (prior sd circuit_sd) + slope * advantage + gap_coef * gap."""
    eras = sorted(events.era.unique())
    keys = sorted(set(zip(events.era, events.circuit)))
    ei = {e: i for i, e in enumerate(eras)}
    ci = {k: i for i, k in enumerate(keys)}
    n, E, C = len(events), len(eras), len(keys)
    X = np.zeros((n, E + C + 2))
    X[np.arange(n), events.era.map(ei).to_numpy()] = 1
    X[np.arange(n), E + np.array([ci[k] for k in zip(events.era, events.circuit)])] = 1
    X[:, E + C] = events.advantage.to_numpy(float)
    X[:, E + C + 1] = events.gap.to_numpy(float)
    prec = np.r_[np.full(E, 1e-4), np.full(C, 1 / circuit_sd ** 2), 1e-4, 1e-4]
    w = _logistic(X, events.passed.to_numpy(float), prec)
    grp = events.groupby(["era", "circuit"]).passed.agg(["size", "sum"])
    circuits = {e: {} for e in eras}
    for (e, c), i in ci.items():
        circuits[e][c] = {"intercept": float(w[ei[e]] + w[E + i]), "close_laps": int(grp.loc[(e, c), "size"]),
                          "passes": int(grp.loc[(e, c), "sum"])}
    return {"intercept": {e: float(w[ei[e]]) for e in eras}, "slope": float(w[E + C]), "gap": float(w[E + C + 1]),
            "circuits": circuits}


def passing_params(fit: dict, era: str, circuit: str):
    """(intercept, slope, gap coefficient) for a circuit; a circuit with no close laps takes the era's average."""
    c = fit["circuits"].get(era, {}).get(circuit)
    a = c["intercept"] if c else fit["intercept"].get(era, float(np.mean(list(fit["intercept"].values()))))
    return a, fit["slope"], fit["gap"]


def needed_advantage(fit: dict, era: str, circuit: str) -> float:
    """The pace advantage, s/lap, that gives an even chance of a pass within NEED_LAPS laps from NEED_GAP_S."""
    a, s, g = passing_params(fit, era, circuit)
    p = 1 - (1 - NEED_CHANCE) ** (1 / NEED_LAPS)
    return float((np.log(p / (1 - p)) - a - g * NEED_GAP_S) / s)
