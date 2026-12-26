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
HUBER_S = 2.0             # undercut correction: residuals beyond this count less (slow stops, spins)
BISQUARE_C = 4.685         # Tukey's constant, in robust standard deviations
MIN_SWINGS = 20           # fewer real attempts than this: no undercut correction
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
            "defender_compound", "defender_age", "defender_next", "attacker_ahead", "gap_after"]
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
                             attacker_ahead=bool(cum[att][j] < cum[dfd][j]),
                             gap_after=float(cum[att][j] - cum[dfd][j])))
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


CHECK_RACES = 400         # simulated races per real attempt


def undercut_swings(attempts: pd.DataFrame, model: dict, facts: dict) -> pd.DataFrame:
    """Each real attempt's change in gap (gap_after - gap) less the model's noise-free one, at equal pace.
    Columns: session_key, cover, residual (> 0: the car that stopped first did worse than the model said)."""
    from strategy_engine.sim.simulator import make_context
    from strategy_engine.sim.undercut import Car, expected_swing
    rows = []
    for _, r in attempts.iterrows():
        if r.circuit not in facts.get(r.era, {}) or r.circuit not in model["base_lap"].get(r.era, {}):
            continue
        ctx = make_context(model, facts, r.era, r.circuit, n=1, seed=0)
        try:
            pred = expected_swing(ctx, Car(r.attacker_compound, int(r.attacker_age), r.attacker_next,
                                           int(r.attacker_pit)),
                                  Car(r.defender_compound, int(r.defender_age), r.defender_next, int(r.defender_pit)),
                                  int(r.lap))
        except (ValueError, KeyError):
            continue
        rows.append(dict(session_key=int(r.session_key), cover=int(r.defender_pit - r.attacker_pit),
                         residual=float(r.gap_after - r.gap - pred)))
    return pd.DataFrame(rows, columns=["session_key", "cover", "residual"])


def fit_undercut_correction(swings: pd.DataFrame, exclude_session: Optional[int] = None) -> dict:
    """residual = at_stop_s + per_lap_s * cover, by robust regression: Huber, then Tukey's bisquare, so slow
    stops and spins (residuals far from the line, nearly all one way) carry no weight. Fewer than MIN_SWINGS
    attempts: no correction."""
    sw = swings if exclude_session is None else swings[swings.session_key != exclude_session]
    n = int(len(sw))
    if n < MIN_SWINGS:
        return {"at_stop_s": 0.0, "per_lap_s": 0.0, "n": n}
    X = np.column_stack([np.ones(n), sw.cover.to_numpy(float)])
    y = sw.residual.to_numpy(float)
    w = np.ones(n)
    for _ in range(50):
        b = np.linalg.lstsq(X * np.sqrt(w)[:, None], y * np.sqrt(w), rcond=None)[0]
        r = np.abs(y - X @ b)
        w = np.where(r <= HUBER_S, 1.0, HUBER_S / np.maximum(r, 1e-9))
    for _ in range(50):
        r = y - X @ b
        c = BISQUARE_C * max(1.4826 * float(np.median(np.abs(r - np.median(r)))), 1e-6)
        w = np.where(np.abs(r) < c, (1 - (r / c) ** 2) ** 2, 0.0)
        b = np.linalg.lstsq(X * np.sqrt(w)[:, None], y * np.sqrt(w), rcond=None)[0]
    return {"at_stop_s": round(float(b[0]), 3), "per_lap_s": round(float(b[1]), 3), "n": n}


def predict_undercuts(attempts: pd.DataFrame, model: dict, facts: dict, pace: Optional[dict] = None,
                      correction=None) -> pd.DataFrame:
    """Each real attempt predicted by the two-car simulation from the gap and both cars' tyres and stop laps.
    pace: {(session_key, driver): s/lap against the field, as it stood before the race}; when both cars have one,
    the cars run at those paces, otherwise at equal pace. correction: an UndercutCorrection dict, or a function
    of the session_key giving one (to leave each race out of its own). Columns: session_key, p (chance the car that stopped
    first is ahead after both stops), y (it was), cover (laps between the stops), pace_known."""
    from strategy_engine.sim.simulator import make_context
    from strategy_engine.sim.undercut import Car, Passing, UndercutCorrection, two_car
    never = Passing(-30.0, 0.0, 0.0)
    corr_for = correction if callable(correction) else (lambda sk: correction)
    pace = pace or {}
    rows = []
    for _, r in attempts.iterrows():
        if r.circuit not in facts.get(r.era, {}) or r.circuit not in model["base_lap"].get(r.era, {}):
            continue
        pa, pd_ = pace.get((int(r.session_key), r.attacker)), pace.get((int(r.session_key), r.defender))
        known = pa is not None and pd_ is not None
        ctx = make_context(model, facts, r.era, r.circuit, n=CHECK_RACES, seed=0)
        try:
            res = two_car(ctx, Car(r.attacker_compound, int(r.attacker_age), r.attacker_next, int(r.attacker_pit),
                                   pa if known else 0.0),
                          Car(r.defender_compound, int(r.defender_age), r.defender_next, int(r.defender_pit),
                              pd_ if known else 0.0),
                          float(r.gap), int(r.lap), never,
                          correction=UndercutCorrection.from_dict(corr_for(int(r.session_key))))
        except (ValueError, KeyError):
            continue
        rows.append(dict(session_key=int(r.session_key), p=res["ahead_after_stops"], y=bool(r.attacker_ahead),
                         cover=int(r.defender_pit - r.attacker_pit), pace_known=known))
    return pd.DataFrame(rows, columns=["session_key", "p", "y", "cover", "pace_known"])


def score_undercuts(pred: pd.DataFrame) -> dict:
    """The predictions scored against what happened, and against "the car that stops first wins", "the car ahead
    keeps it" and the overall share."""
    if pred.empty:
        return {"n": 0}
    p, y, cover = pred.p.to_numpy(float), pred.y.to_numpy(bool), pred.cover.to_numpy(int)
    yf = y.astype(float)
    score = lambda q: {"accuracy": round(float(((q > 0.5) == y).mean()), 3), "brier": round(float(((q - yf) ** 2).mean()), 3)}
    return {"n": len(y), "with_pace": int(pred.pace_known.sum()), "attacker_ahead": round(float(yf.mean()), 3),
            "model": score(p), "pit_first": score(np.ones_like(p)), "ahead_keeps": score(np.zeros_like(p)),
            "base_rate": score(np.full_like(p, yf.mean())),
            "by_cover": [{"cover_laps": int(c), "n": int((cover == c).sum()),
                          "real": round(float(yf[cover == c].mean()), 3), "predicted": round(float(p[cover == c].mean()), 3)}
                         for c in sorted(set(cover))]}


def undercut_check(attempts: pd.DataFrame, model: dict, facts: dict, pace: Optional[dict] = None,
                   correction=None) -> dict:
    return score_undercuts(predict_undercuts(attempts, model, facts, pace, correction))


def held_out_log_loss(events: pd.DataFrame, folds: int = 5, seed: int = 0) -> dict:
    """Log loss per close lap on races left out, for the model, the model without circuit differences, and one
    pass rate for every lap."""
    rng = np.random.default_rng(seed)
    races = rng.permutation(events.session_key.unique())
    fold = events.session_key.map({s: i % folds for i, s in enumerate(races)})
    ll = lambda q, y: float(-(y * np.log(np.clip(q, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - q, 1e-6, 1))).sum())
    tot = {"model": 0.0, "no_circuit": 0.0, "one_rate": 0.0}
    for k in range(folds):
        tr, te = events[fold != k], events[fold == k]
        y = te.passed.to_numpy(float)
        for name, sd in (("model", CIRCUIT_SD), ("no_circuit", 1e-3)):
            f = fit_passing(tr, circuit_sd=sd)
            a = np.array([passing_params(f, e, c)[0] for e, c in zip(te.era, te.circuit)])
            tot[name] += ll(1 / (1 + np.exp(-(a + f["slope"] * te.advantage + f["gap"] * te.gap))), y)
        tot["one_rate"] += ll(np.full(len(te), tr.passed.mean()), y)
    return {k: round(v / len(events), 4) for k, v in tot.items()}


def build_passing(laps: pd.DataFrame, model: dict, facts: dict) -> dict:
    """passing.json: the passing fit on dry races, what each circuit needs, and the held-out checks."""
    wet = set(laps.loc[laps.rainfall.astype(bool), "session_key"])
    events, attempts = [], []
    for sk, race in laps.groupby("session_key"):
        if sk in wet:
            continue
        era = race.era.iloc[0]
        adv = race_advantage(race, model["fuel_s_per_lap"][era], model["breakpoints"][era])
        if adv is not None:
            events.append(close_pairs(race, adv))
        attempts.append(undercut_attempts(race))
    events = [e for e in events if len(e)]
    events = pd.concat(events, ignore_index=True) if events else pd.DataFrame(columns=["lap"])
    events = events[events.lap >= 2]
    if events.empty:
        return {"fit": None, "needs": {}, "check": {"close_laps": 0, "passes": 0, "races": 0,
                                                    "wet_races_left_out": len(wet), "undercuts": {"n": 0}}}
    attempts = [a for a in attempts if len(a)]
    attempts = pd.concat(attempts, ignore_index=True) if attempts else pd.DataFrame()
    fit = fit_passing(events)
    needs = {e: {c: round(needed_advantage(fit, e, c), 2) for c in cs} for e, cs in fit["circuits"].items()}
    swings = undercut_swings(attempts, model, facts) if len(attempts) else pd.DataFrame(
        columns=["session_key", "cover", "residual"])
    held = {}                                            # each race's correction, fitted without it
    held_out = lambda sk: held.setdefault(sk, fit_undercut_correction(swings, exclude_session=sk))
    return {"fit": fit, "needs": needs, "undercut_correction": fit_undercut_correction(swings),
            "check": {"close_laps": int(len(events)), "passes": int(events.passed.sum()),
                      "races": int(events.session_key.nunique()), "wet_races_left_out": len(wet),
                      "log_loss": held_out_log_loss(events),
                      "undercuts": (undercut_check(attempts, model, facts, correction=held_out)
                                  if len(attempts) else {"n": 0})}}
