"""Driver and team race pace.

Each race's tyre fit already gives every driver's fuel- and tyre-corrected pace on clean laps. Per season:

    gap[i]          = team[t, k] + suit[t, k] + seat[j] + shift[k] + e[i],   e ~ N(0, se_i² + tau²)
    team[t, 0]      ~ N(0, 1)        team[t, k] - team[t, k-1] ~ N(0, omega²)   (the trend: upgrades, form)
    suit[t, k]      ~ N(0, kappa²)   (one race only: how well the car suits that track, shared by teammates)
    seat[j]         ~ N(0, sigma_d²) (a driver in a team; a mid-season move is a new seat)
    shift[k]        ~ N(0, 2²)       (the field median the gaps are measured from moves race to race)

for race i of round k by a driver in seat j of team t. It is linear and Gaussian, so the posterior is exact; the
four spreads are chosen by marginal likelihood, one at a time over a grid until none moves. Without the
one-race term a car that suits some tracks looks like a car that keeps changing. Gaps are s/lap; negative is faster.
"""
from itertools import combinations
from typing import Dict, Optional

import numpy as np
import pandas as pd

from strategy_engine.model.degradation import (CLIFF_FOLDS, CLIFF_MIN_GAIN, CLIFF_MIN_SE, _clean, _curve_change,
                                               _stint_changes, fit_races)
from strategy_engine.model.linear import fit_race

MIN_LAPS = 10            # clean laps a driver needs in a race to have a pace that race
MIN_SHARED = 3           # races two teammates need together to be compared
BAND = (10, 90)          # 80% bands
OMEGA = (0.005, 0.01, 0.02, 0.04, 0.08, 0.15, 0.25, 0.4)
SIGMA_D = (0.03, 0.06, 0.1, 0.2, 0.35, 0.6)
TAU = (0.05, 0.1, 0.2, 0.3, 0.5, 0.8)
KAPPA = (0.01, 0.05, 0.1, 0.2, 0.3, 0.5)
WEAR_SHRINK = 50.0       # s² of evidence a team's wear factor needs to move far from 1
TEAM_LINEAGE = {"AlphaTauri": "Racing Bulls", "RB": "Racing Bulls", "Alfa Romeo": "Sauber", "Kick Sauber": "Sauber"}


# ---- per-race pace -------------------------------------------------------------------------------------

def race_paces(laps: pd.DataFrame, fuel: float, bps: Dict[str, int], phi: float = 0.6) -> pd.DataFrame:
    """Each driver's gap to the field median in each race, s/lap, from the race's tyre fit. se allows for lap
    noise that persists from lap to lap (AR(1) coefficient phi). Races whose compound offsets the fit cannot
    identify (no driver ran two compounds) are left out: their driver gaps would carry the tyre difference."""
    clean = _clean(laps)
    inflate = np.sqrt((1 + phi) / (1 - phi))
    rows = []
    for sk, d in clean.groupby("session_key"):
        if d.driver.nunique() < 2:
            continue
        fit = fit_race(d, fuel, bps)
        if any(p.get("offset_valid") is False for p in fit.params.values()):
            continue
        n = d.driver.value_counts()
        drivers = [x for x in fit.driver_offset if n.get(x, 0) >= MIN_LAPS]
        if len(drivers) < 2:
            continue
        mid = float(np.median([fit.driver_offset[x] for x in drivers]))
        team = d.groupby("driver").team.agg(lambda s: s.mode().iloc[0])
        first = d.iloc[0]
        for x in drivers:
            rows.append(dict(season=int(first.season), round=int(first["round"]), era=first.era,
                             circuit=first.circuit, session_key=int(sk), driver=x, team=team[x],
                             gap=fit.driver_offset[x] - mid, se=float(fit.residual_sd * inflate / np.sqrt(n[x])),
                             n=int(n[x])))
    return pd.DataFrame(rows, columns=["season", "round", "era", "circuit", "session_key", "driver", "team",
                                       "gap", "se", "n"])


# ---- the season model ----------------------------------------------------------------------------------

class _Design:
    def __init__(self, df: pd.DataFrame):
        self.rounds = sorted(df["round"].unique())
        self.teams = sorted(df.team.unique())
        self.seats = sorted(set(zip(df.driver, df.team)))
        K, T, S = len(self.rounds), len(self.teams), len(self.seats)
        self.K, self.T, self.S = K, T, S
        self.P = 2 * T * K + S + K       # trend, one-race suit, seats, shifts
        ki = {r: i for i, r in enumerate(self.rounds)}
        ti = {t: i for i, t in enumerate(self.teams)}
        si = {s: i for i, s in enumerate(self.seats)}
        n = len(df)
        X = np.zeros((n, self.P))
        k = df["round"].map(ki).to_numpy()
        t = df.team.map(ti).to_numpy()
        s = np.array([si[(a, b)] for a, b in zip(df.driver, df.team)])
        X[np.arange(n), t * K + k] = 1
        X[np.arange(n), T * K + t * K + k] = 1
        X[np.arange(n), 2 * T * K + s] = 1
        X[np.arange(n), 2 * T * K + S + k] = 1
        self.X, self.y, self.se2 = X, df.gap.to_numpy(float), df.se.to_numpy(float) ** 2

    def prior_precision(self, omega: float, sigma_d: float, kappa: float) -> np.ndarray:
        K, T, S = self.K, self.T, self.S
        Q = np.zeros((self.P, self.P))
        rw = np.zeros((K, K))
        rw[0, 0] = 1.0
        for i in range(1, K):          # random walk: (x_i - x_{i-1})² / omega²
            rw[i, i] += 1 / omega ** 2; rw[i - 1, i - 1] += 1 / omega ** 2
            rw[i, i - 1] -= 1 / omega ** 2; rw[i - 1, i] -= 1 / omega ** 2
        for t in range(T):
            Q[t * K:(t + 1) * K, t * K:(t + 1) * K] = rw
        Q[T * K:2 * T * K, T * K:2 * T * K] = np.eye(T * K) / kappa ** 2
        o = 2 * T * K
        Q[o:o + S, o:o + S] = np.eye(S) / sigma_d ** 2
        Q[o + S:, o + S:] = np.eye(K) / 4.0
        return Q

    def posterior(self, omega, sigma_d, tau, kappa):
        Q = self.prior_precision(omega, sigma_d, kappa)
        w = 1.0 / (self.se2 + tau ** 2)
        P = Q + (self.X.T * w) @ self.X
        b = self.X.T @ (w * self.y)
        L = np.linalg.cholesky(P)
        mean = np.linalg.solve(L.T, np.linalg.solve(L, b))
        # log marginal likelihood of y ~ N(0, X Q⁻¹ Xᵀ + diag(1/w))
        _, logdet_q = np.linalg.slogdet(Q)
        logml = -0.5 * (2 * np.log(np.diag(L)).sum() - logdet_q - np.log(w).sum()
                        + (w * self.y) @ self.y - b @ mean + len(self.y) * np.log(2 * np.pi))
        return mean, L, float(logml)

    def best(self):
        """Spreads (omega, sigma_d, tau, kappa) by marginal likelihood: each in turn over its grid, until a full
        pass changes none."""
        grids = (OMEGA, SIGMA_D, TAU, KAPPA)
        h = [g[len(g) // 2] for g in grids]
        cache = {}
        ml = lambda x: cache.setdefault(tuple(x), self.posterior(*x))[2]
        for _ in range(6):
            before = list(h)
            for i, g in enumerate(grids):
                h[i] = max(g, key=lambda v: ml(h[:i] + [v] + h[i + 1:]))
            if h == before:
                break
        mean, L, _ = cache[tuple(h)]
        return mean, L, tuple(h)

    def team_path(self, v):
        return v[..., :self.T * self.K].reshape(v.shape[:-1] + (self.T, self.K))

    def suit(self, v):
        return v[..., self.T * self.K:2 * self.T * self.K].reshape(v.shape[:-1] + (self.T, self.K))

    def seat(self, v):
        return v[..., 2 * self.T * self.K:2 * self.T * self.K + self.S]


def _band(draws: np.ndarray) -> dict:
    lo, hi = np.percentile(draws, BAND)
    return {"gap": round(float(np.median(draws)), 3), "lo": round(float(lo), 3), "hi": round(float(hi), 3)}


def fit_season(df: pd.DataFrame, n_draws: int = 2000, seed: int = 0) -> dict:
    """Team ranking (average gap to the fastest car over the season, and round by round), driver seats and
    teammate gaps, with 80% bands. df: race_paces rows for one season."""
    df = df.reset_index(drop=True)
    des = _Design(df)
    mean, L, (omega, sigma_d, tau, kappa) = des.best()
    z = np.random.default_rng(seed).standard_normal((n_draws, des.P))
    draws = mean + np.linalg.solve(L.T, z.T).T
    trend = des.team_path(draws)                                  # (draws, T, K)
    race = trend + des.suit(draws)
    to_fastest = race - race.min(axis=1, keepdims=True)           # behind that race's fastest car
    lead = trend.min(axis=1, keepdims=True)                       # the leading car's underlying pace
    trend_gap, race_gap = trend - lead, race - lead               # race_gap < 0: quicker than that, this once
    raced = {(t, k) for t, k in zip(df.team, df["round"])}
    circuit = df.drop_duplicates("round").set_index("round").circuit
    teams = []
    for ti, team in enumerate(des.teams):
        on = [ki for ki, r in enumerate(des.rounds) if (team, r) in raced]
        season = to_fastest[:, ti, on].mean(axis=1)
        rounds = [{"round": int(r), "circuit": circuit[r], "measured": (team, r) in raced,
                   **_band(race_gap[:, ti, ki]),
                   "trend": round(float(np.median(trend_gap[:, ti, ki])), 3)} for ki, r in enumerate(des.rounds)]
        teams.append({"team": team, **_band(season), "races": len(on), "rounds": rounds})
    teams.sort(key=lambda t: t["gap"])

    seat = des.seat(draws)
    races = df.groupby(["driver", "team"]).size()
    drivers = [{"driver": d, "team": t, "races": int(races[(d, t)]), **_band(seat[:, j])}
               for j, (d, t) in enumerate(des.seats)]

    gaps = df.set_index(["round", "driver", "team"]).gap
    teammates = []
    for team in des.teams:
        mine = [j for j, s in enumerate(des.seats) if s[1] == team]
        for a, b in combinations(mine, 2):
            (da, _), (db, _) = des.seats[a], des.seats[b]
            ra = set(df[(df.driver == da) & (df.team == team)]["round"])
            rb = set(df[(df.driver == db) & (df.team == team)]["round"])
            shared = sorted(ra & rb)
            if len(shared) < MIN_SHARED:
                continue
            diff = seat[:, a] - seat[:, b]
            if np.median(diff) > 0:                               # name the faster driver first
                (da, db), diff = (db, da), -diff
            faster = sum(gaps[(r, da, team)] < gaps[(r, db, team)] for r in shared)
            teammates.append({"team": team, "driver": da, "teammate": db, "races": len(shared),
                              "faster_in": int(faster), **_band(diff)})
    return {"teams": teams, "drivers": drivers, "teammates": teammates,
            "spreads": {"team_drift": omega, "team_race": kappa, "driver": sigma_d, "race_noise": tau},
            "rounds": [int(r) for r in des.rounds]}


# ---- held-out check ------------------------------------------------------------------------------------

def forecast_check(df: pd.DataFrame, min_rounds: int = 3) -> dict:
    """Predict each race from the season's earlier races only: team pace as it stood after the last race plus
    the driver's seat, against the driver's previous race and their season-to-date average. Gaps are centred
    per race (only who is faster than whom is predicted), and MAE is in s/lap over drivers all three can
    predict."""
    errs = {"model": [], "last_race": [], "season_mean": []}
    races = 0
    for _, season in df.groupby("season"):
        rounds = sorted(season["round"].unique())
        for i in range(min_rounds, len(rounds)):
            train = season[season["round"].isin(rounds[:i])].reset_index(drop=True)
            test = season[season["round"] == rounds[i]]
            des = _Design(train)
            mean, _, _ = des.best()
            path, seat = des.team_path(mean), des.seat(mean)
            ti = {t: j for j, t in enumerate(des.teams)}
            si = {s: j for j, s in enumerate(des.seats)}
            hist = train.sort_values("round").groupby("driver").gap
            last, avg = hist.last(), hist.mean()
            rows = [(path[ti[t], -1] + seat[si[(d, t)]] if (d, t) in si else path[ti[t], -1], last[d], avg[d], g)
                    for d, t, g in zip(test.driver, test.team, test.gap) if t in ti and d in last.index]
            if len(rows) < 3:
                continue
            a = np.array(rows, float)
            a -= a.mean(axis=0)
            for c, name in enumerate(errs):
                errs[name].extend(np.abs(a[:, c] - a[:, 3]))
            races += 1
    out = {k: round(float(np.mean(v)), 4) if v else None for k, v in errs.items()}
    return {**out, "n": len(errs["model"]), "races": races}


def pre_race_pace(df: pd.DataFrame, min_rounds: int = 3) -> pd.DataFrame:
    """Each driver's pace as it stood before each race (session_key, driver, pace in s/lap against the field),
    from the season's earlier races only, as forecast_check predicts it. Races before round min_rounds + 1 and
    drivers with no earlier race that season have none."""
    rows = []
    for _, season in df.groupby("season"):
        rounds = sorted(season["round"].unique())
        for i in range(min_rounds, len(rounds)):
            train = season[season["round"].isin(rounds[:i])].reset_index(drop=True)
            test = season[season["round"] == rounds[i]]
            des = _Design(train)
            mean, _, _ = des.best()
            path, seat = des.team_path(mean), des.seat(mean)
            ti = {t: j for j, t in enumerate(des.teams)}
            si = {s: j for j, s in enumerate(des.seats)}
            seen = set(train.driver)
            for sk, d, t in zip(test.session_key, test.driver, test.team):
                if t in ti and d in seen:
                    rows.append(dict(session_key=int(sk), driver=d, team=t,
                                     pace=float(path[ti[t], -1] + (seat[si[(d, t)]] if (d, t) in si else 0.0))))
    return pd.DataFrame(rows, columns=["session_key", "driver", "team", "pace"])


# ---- does a team wear its tyres differently? -----------------------------------------------------------

def team_wear_check(laps: pd.DataFrame, fuel: float, bps: Dict[str, int]) -> dict:
    """Whether a per-team wear factor predicts held-out races' within-stint lap-time change better than the
    race's own tyre curve alone. Races are split into folds; each team's factor (least squares, shrunk towards
    1) is learnt on the other folds. Kept only on the cliff test: the median race's gain beats CLIFF_MIN_SE
    robust standard errors and CLIFF_MIN_GAIN. Team names are joined across renames."""
    clean = _clean(laps)
    fits = fit_races(clean, fuel, bps)
    ch = _stint_changes(clean, fuel)
    pred = np.full(len(ch), np.nan)
    for i, (sk, comp, key, age, age0) in enumerate(zip(ch.session_key, ch.compound, ch.key, ch.tire_age, ch.age0)):
        p = fits.get(int(sk)) and fits[int(sk)].params.get(comp)
        if p:
            pred[i] = _curve_change(p["b1"], p.get("b2", 0.0), bps.get(key), age, age0)
    ch = ch.assign(pred=pred, lineage=ch.team.replace(TEAM_LINEAGE))[np.isfinite(pred)]

    def factors(rows):
        g = rows.assign(pd_=rows.pred * rows.delta, pp=rows.pred ** 2).groupby("lineage")[["pd_", "pp"]].sum()
        return ((g.pd_ + WEAR_SHRINK) / (g.pp + WEAR_SHRINK)).to_dict()

    races = sorted(ch.session_key.unique())
    fold = {sk: i % CLIFF_FOLDS for i, sk in enumerate(races)}
    gains = []
    for f in range(CLIFF_FOLDS):
        test = ch[ch.session_key.map(fold) == f]
        if test.empty:
            continue
        k = test.lineage.map(factors(ch[ch.session_key.map(fold) != f])).fillna(1.0)
        for _, idx in test.groupby("session_key").indices.items():
            t = test.iloc[idx]
            gains.append(float(np.mean(np.abs(t.pred - t.delta)) - np.mean(np.abs(k.iloc[idx] * t.pred - t.delta))))
    if len(gains) < 3:
        return {"kept": False, "gain": None, "gain_se": None, "races": len(gains), "factors": {}}
    g = np.array(gains)
    mid = float(np.median(g))
    se = float(1.2533 * 1.4826 * np.median(np.abs(g - mid)) / np.sqrt(len(g)))
    return {"kept": bool(mid > max(CLIFF_MIN_SE * se, CLIFF_MIN_GAIN)), "gain": round(mid, 4),
            "gain_se": round(se, 4), "races": len(g),
            "factors": {t: round(float(v), 3) for t, v in sorted(factors(ch).items())}}


def fit_pace(laps: pd.DataFrame, model: dict) -> dict:
    """Everything the Pace page shows, per season, plus the held-out and wear checks per era."""
    seasons, checks = {}, {}
    for era, d in laps.groupby("era"):
        fuel = model["fuel_s_per_lap"][era]
        bps = model["breakpoints"][era]
        paces = race_paces(d, fuel, bps, phi=(model.get("noise_ar1") or {}).get(era, 0.6))
        for s, p in paces.groupby("season"):
            seasons[str(int(s))] = {"era": era, **fit_season(p)}
        checks[era] = {"forecast": forecast_check(paces), "team_wear": team_wear_check(d, fuel, bps),
                       "races": int(paces.session_key.nunique()),
                       "races_left_out": int(d.session_key.nunique() - paces.session_key.nunique())}
    return {"seasons": seasons, "checks": checks}
