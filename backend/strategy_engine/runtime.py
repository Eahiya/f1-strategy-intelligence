"""Runtime engine: loads pipeline artifacts once and answers API queries."""
import json
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd

from strategy_engine.config import DEFAULT_ERA, ERAS
from strategy_engine.data.trace import IncompleteTiming, race_trace

PIT_LOSS_FALLBACK_S = 22.0   # a typical stop, for a circuit with no fitted figure in any era
from strategy_engine.eval.backtest import neutralised_periods, stint_deltas
from strategy_engine.sim.optimizer import allowed_compounds, is_legal, optimize, ranked_entry
from strategy_engine.model.passing import passing_params
from strategy_engine.sim.field import field_race, real_plans, traffic_ranking
from strategy_engine.sim.undercut import Car, Passing, UndercutCorrection, two_car
from strategy_engine.sim.simulator import (Scenarios, Strategy, compound_params, draw_scenarios, make_context,
                                          pool_key, simulate)

MAX_POINTS = 400


class NotFound(KeyError):
    pass


class Illegal(ValueError):
    pass


def _read(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


UNDERCUT_COVERS = (1, 2, 3)
UNDERCUT_RACES = 2000
FIELD_RACES = 300
TRAFFIC_TOP = 5           # plans raced against the field when ranking by finishing place
FIELD_CARS = 20         # when the build has no driver pace for the era


class Engine:
    def __init__(self, laps, facts, model, backtest, funnel, races, tracks=None, pace=None, passing=None):
        self.laps, self.facts, self.model = laps, facts, model
        self.passing = passing or {"fit": None, "needs": {}, "check": {}}
        self.tracks = tracks or {}
        self.pace_fits = pace or {"seasons": {}, "checks": {}}
        self.backtest, self.funnel, self.races_meta = backtest or {}, funnel or {}, races or []
        self._deltas = stint_deltas(laps, model["fuel_s_per_lap"]) if len(laps) else laps
        self._opt = lru_cache(maxsize=256)(self._optimize_uncached)

    @classmethod
    def load(cls, artifact_dir) -> "Engine":
        d = Path(artifact_dir)
        laps = pd.read_parquet(d / "laps.parquet")
        return cls(laps, _read(d / "circuits.json"), _read(d / "model.json"), _read(d / "backtest.json"),
                   _read(d / "funnel.json"), _read(d / "races.json"), _read(d / "tracks.json"),
                   _read(d / "pace.json"), _read(d / "passing.json"))

    # ---- lookups -------------------------------------------------------------------------------------
    def eras(self) -> dict:
        eras = sorted(self.model["circuits"], reverse=True)
        return {"eras": eras, "default": DEFAULT_ERA if DEFAULT_ERA in eras else eras[0]}

    def _facts(self, era: str, circuit: Optional[str] = None):
        if era not in self.facts or era not in self.model["circuits"]:
            raise NotFound(f"unknown era '{era}'")
        if circuit is None:
            return self.facts[era]
        if circuit not in self.facts[era] or circuit not in self.model["base_lap"][era]:
            raise NotFound(f"no data for circuit '{circuit}' in era {era}")
        return self.facts[era][circuit]

    def circuits(self, era: str) -> List[dict]:
        out = []
        for cid, f in self._facts(era).items():
            if cid not in self.model["base_lap"][era]:
                continue
            out.append({"id": cid, "name": f["name"], "country": f["country"], "race_laps": f["race_laps"],
                        "n_races": f["n_races"], "pit_loss_s": f["pit_loss_s"], "pit_loss_sc_s": f["pit_loss_sc_s"],
                        "pit_loss_sc_later_s": f.get("pit_loss_sc_later_s", f["pit_loss_sc_s"]),
                        "sc_per_race": f["sc_per_race"], "vsc_per_race": f["vsc_per_race"],
                        "allocation": f["allocation"], "max_stint": f["max_stint"],
                        "pass_needs_s": self.passing["needs"].get(era, {}).get(cid)})
        return sorted(out, key=lambda c: c["name"])

    # ---- degradation ---------------------------------------------------------------------------------
    def degradation(self, era: str, circuit: str) -> dict:
        fc = self._facts(era, circuit)
        ctx = make_context(self.model, self.facts, era, circuit, n=1)
        comps = {}
        local = self.model["circuits"][era].get(circuit, {})
        for label in allowed_compounds(fc, ctx.params):
            p = compound_params(self.model, fc, era, circuit, label)
            bp = p["breakpoint"]
            ages = np.arange(0, fc["max_stint"][label] + 1)
            hinge = np.maximum(0, ages - bp)
            mean = p["offset"] + p["b1"] * ages + p["b2"] * hinge
            boot = np.asarray(self.model["bootstrap"].get(era, {}).get(circuit, {}).get(label) or [], float)
            if len(boot):
                draws = boot[:, :1] + boot[:, 1:2] * ages + boot[:, 2:3] * hinge
                lo, hi = np.percentile(draws, 10, axis=0), np.percentile(draws, 90, axis=0)
            else:
                lo = hi = mean
            pts = self._deltas[(self._deltas.era == era) & (self._deltas.circuit == circuit)
                               & (self._deltas.compound == label)]
            n_local = local.get(label, {}).get("n_stints", 0)
            observed_to = (min(int(pts.tire_age.max()), int(ages[-1])) if n_local and len(pts) else None)
            if len(pts) > MAX_POINTS:
                pts = pts.sample(MAX_POINTS, random_state=0)
            anchor = p["offset"] + p["b1"] * pts.age_first + p["b2"] * np.maximum(0, pts.age_first - bp)
            comps[label] = {
                "params": {k: p[k] for k in ("offset", "b1", "b2", "breakpoint")},
                "grade": (fc.get("allocation") or {}).get(label),
                "weight_local": local.get(label, {}).get("weight_local", 0.0),
                "n_stints": n_local,
                "observed_to": observed_to,
                "pooled_toward": pool_key(self.model, fc, era, circuit, label),
                "curve": [{"age": int(a), "mean": round(float(m), 3), "p10": round(float(min(l, m)), 3),
                           "p90": round(float(max(h, m)), 3)} for a, m, l, h in zip(ages, mean, lo, hi)],
                "points": [{"age": int(a), "delta": round(float(d), 3)}
                           for a, d in zip(pts.tire_age, pts.delta + anchor)],
            }
        m = float(self.model.get("management", {}).get(era, {}).get("m", 0.0))
        if m > 0:
            sentence = (f"Drivers planning a longer stint manage their tyres: each extra 10 planned laps cuts the "
                        f"wear rate by about {1 - np.exp(-m):.0%}. Curves show a 20-lap plan.")
        else:
            sentence = "No reliable link between planned stint length and wear rate in this era's data."
        return {"circuit": circuit, "name": fc["name"], "era": era, "compounds": comps,
                "management": {"per_10_laps": round(m, 3), "sentence": sentence}}

    def track(self, circuit: str) -> dict:
        """The circuit's outline for the track map, traced from real car positions."""
        if circuit not in self.tracks:
            raise NotFound(f"no track outline for circuit '{circuit}'")
        return {"circuit": circuit, **self.tracks[circuit]}

    # ---- strategy ------------------------------------------------------------------------------------
    def _optimize_uncached(self, era, circuit, sc, pit):
        return optimize(self.model, self.facts, era, circuit, sc_override=sc, pit_loss_override=pit)

    def optimize(self, era: str, circuit: str, sc_per_race=None, pit_loss_s=None) -> dict:
        self._facts(era, circuit)
        key = lambda v: None if v is None else round(float(v), 2)
        return self._opt(era, circuit, key(sc_per_race), key(pit_loss_s))

    def simulate(self, era: str, circuit: str, compounds, pit_laps, sc_per_race=None, pit_loss_s=None) -> dict:
        fc = self._facts(era, circuit)
        ctx = make_context(self.model, self.facts, era, circuit, n=2000, sc_override=sc_per_race,
                           pit_loss_override=pit_loss_s)
        s = self._strategy(fc, ctx, compounds, pit_laps)
        best = self.optimize(era, circuit, sc_per_race, pit_loss_s)["ranked"][0]
        scen = draw_scenarios(ctx, self.model)
        mine = simulate(s, ctx, self.model, scen)
        opt = simulate(Strategy(tuple(best["compounds"]), tuple(best["pit_laps"])), ctx, self.model, scen)
        entry = ranked_entry(s, mine, best_mean=opt.total.mean())
        entry["rank_vs_optimal"] = {"gap_to_best": round(float(mine.total.mean() - opt.total.mean()), 3),
                                    "win_prob_vs_best": round(float((mine.total < opt.total).mean()), 4),
                                    "best_label": best["label"]}
        return entry

    def compare(self, era: str, circuit: str, plans, sc_per_race=None, pit_loss_s=None) -> dict:
        """Two plans on the same simulated races: how often the first finishes ahead and by how much.
        Margins are B minus A in seconds, so a positive margin means A was faster."""
        if len(plans) != 2:
            raise Illegal("compare exactly two plans")
        fc = self._facts(era, circuit)
        ctx = make_context(self.model, self.facts, era, circuit, n=SIM_RACES, sc_override=sc_per_race,
                           pit_loss_override=pit_loss_s)
        a, b = (self._strategy(fc, ctx, p["compounds"], p["pit_laps"]) for p in plans)
        if a == b:
            raise Illegal("pick two different plans")
        scen = draw_scenarios(ctx, self.model)
        ra, rb = simulate(a, ctx, self.model, scen), simulate(b, ctx, self.model, scen)
        margin = rb.total - ra.total
        ahead = margin > 0
        neutral = (scen.sc | scen.vsc).any(axis=1)
        lo, hi = np.percentile(margin, [1, 99])
        if hi - lo < 1e-6:
            lo, hi = lo - 0.5, hi + 0.5
        edges = np.linspace(lo, hi, COMPARE_BINS + 1)
        counts, _ = np.histogram(np.clip(margin, lo, hi), bins=edges)

        def split(mask):
            n = int(mask.sum())
            return {"races": n, "a_ahead": round(float(ahead[mask].mean()), 4) if n else None}

        return {"era": era, "circuit": circuit, "n_races": SIM_RACES,
                "plans": [{"label": s.label(), "compounds": list(s.compounds), "pit_laps": list(s.pit_laps),
                           "stops": s.stops, "mean": round(float(r.total.mean()), 3)}
                          for s, r in ((a, ra), (b, rb))],
                "a_ahead": round(float(ahead.mean()), 4),
                "margin": {q: round(float(np.percentile(margin, v)), 3)
                           for q, v in (("p10", 10), ("median", 50), ("p90", 90))},
                "histogram": {"edges": [round(float(e), 3) for e in edges], "counts": [int(c) for c in counts]},
                "neutralised": split(neutral), "green": split(~neutral)}

    @staticmethod
    def _strategy(fc, ctx, compounds, pit_laps) -> Strategy:
        s = Strategy(tuple(c.upper() for c in compounds), tuple(int(p) for p in pit_laps))
        if list(s.pit_laps) != sorted(set(s.pit_laps)) or any(p < 1 or p >= ctx.race_laps for p in s.pit_laps):
            raise Illegal(f"pit laps must be increasing and between 1 and {ctx.race_laps - 1}")
        why = is_legal(s, fc, ctx.race_laps, ctx.params)
        if why:
            raise Illegal(why)
        return s

    def sample_race(self, era: str, circuit: str, plans, race=None, sc_per_race=None, pit_loss_s=None) -> dict:
        """One of the 2,000 simulated races, lap by lap, for each plan. The races are the same draws the
        optimiser ranks plans on, so race i here is race i there. Pit losses are added to the in-lap."""
        fc = self._facts(era, circuit)
        ctx = make_context(self.model, self.facts, era, circuit, n=SIM_RACES, sc_override=sc_per_race,
                           pit_loss_override=pit_loss_s)
        strategies = [self._strategy(fc, ctx, p["compounds"], p["pit_laps"]) for p in plans]
        if race is None:
            race = int(np.random.default_rng().integers(SIM_RACES))
        if not 0 <= race < SIM_RACES:
            raise Illegal(f"race must be between 0 and {SIM_RACES - 1}")
        scen = draw_scenarios(ctx, self.model)
        k = slice(race, race + 1)
        one = Scenarios(param_idx=scen.param_idx[k], noise=scen.noise[k], sc=scen.sc[k], vsc=scen.vsc[k])
        ctx1 = replace(ctx, n=1)
        sc, vsc = one.sc[0], one.vsc[0]
        out = []
        for s in strategies:
            res = simulate(s, ctx1, self.model, one)
            laps = res.lap_mean.copy()
            actual = [int(p) for p in res.pit_laps[0]]
            pits, prev_a, prev_p = [], 0, 0
            losses = ctx.stop_losses(sc[None, :], vsc[None, :], np.asarray([actual], int))[0]
            for p, planned, loss in zip(actual, s.pit_laps, losses):
                under = "SC" if sc[p - 1] else "VSC" if vsc[p - 1] else None
                laps[p - 1] += loss
                stretch = (p - prev_a) - (planned - prev_p)      # stint made longer (+) or shorter (-)
                reason = None
                if stretch and under:
                    reason = "neutral"
                elif stretch:
                    reason = "wear_faster" if stretch < 0 else "wear_slower"
                pits.append({"lap": p, "planned": int(planned), "expected": int(prev_a + planned - prev_p),
                             "under": under, "reason": reason, "loss": round(float(loss), 2)})
                prev_a, prev_p = p, planned
            out.append({"label": s.label(), "compounds": list(s.compounds), "pit_laps": actual,
                        "planned_pit_laps": list(s.pit_laps),
                        "stops": s.stops, "total": round(float(res.total[0]), 3),
                        "lap_times": [round(float(t), 3) for t in laps], "pits": pits})
        return {"era": era, "circuit": circuit, "race": race, "n_races": SIM_RACES, "race_laps": ctx.race_laps,
                "pit_loss_s": round(ctx.pit_loss_s, 2), "pit_loss_sc_s": round(ctx.pit_loss_sc_s, 2),
                "pit_loss_sc_later_s": round(ctx.pit_loss_sc_later_s, 2),
                "track": _periods(sc, vsc), "plans": out}

    # ---- races / report ------------------------------------------------------------------------------
    def races(self, era: str) -> List[dict]:
        self._facts(era)
        keys = ("season", "round", "circuit", "name")
        out = [{**{k: r[k] for k in keys}, "excluded_reason": None, "stop_match": r["stop_match"]}
               for r in self.backtest.get("per_race", []) if r["era"] == era]
        out += [{**{k: r[k] for k in keys}, "excluded_reason": r["reason"], "stop_match": None}
                for r in self.backtest.get("excluded", []) if ERAS.get(r["season"]) == era]
        return sorted(out, key=lambda r: (r["season"], r["round"]))

    def replay(self, season: int, rnd: int) -> dict:
        for r in self.backtest.get("per_race", []):
            if r["season"] == season and r["round"] == rnd:
                race = self.laps[self.laps.session_key == r["session_key"]]
                return {**r, "neutralised": neutralised_periods(race)}
        raise NotFound(f"no evaluated race for {season} round {rnd}")

    def trace(self, season: int, rnd: int) -> dict:
        """The real race lap by lap for every car, for the track-map replay."""
        race = self.laps[(self.laps.season == season) & (self.laps["round"] == rnd)]
        if race.empty:
            raise NotFound(f"no lap data for {season} round {rnd}")
        circuit = str(race.circuit.iloc[0])
        # A circuit the era's model has no figures for borrows its pit loss from another era.
        era = str(race.era.iloc[0])
        losses = [f[circuit]["pit_loss_s"] for e, f in sorted(self.facts.items(), key=lambda kv: kv[0] != era)
                  if circuit in f]
        try:
            trace = race_trace(race, float(losses[0]) if losses else PIT_LOSS_FALLBACK_S)
        except IncompleteTiming as e:
            raise NotFound(f"can't replay this race: {e}") from e
        return {"season": season, "round": rnd, "circuit": circuit, "name": str(race.circuit_name.iloc[0]),
                **trace}

    # ---- undercut and track position -------------------------------------------------------------------
    def undercut(self, era: str, circuit: str, lap: int, gap_s: float, you: dict, them: dict,
                 pace_s: float = 0.0) -> dict:
        """You run gap_s behind them before `lap`. Undercut: you stop on `lap` and they cover 1-3 laps later.
        Overcut: they stop on `lap` and you stay out 1-3 laps longer. pace_s: how much quicker you are, s/lap."""
        fc = self._facts(era, circuit)
        R = int(fc["race_laps"])
        if not 1 <= lap <= R - 1 - (UNDERCUT_COVERS[-1] + 1):
            raise Illegal(f"the first stop must be between lap 1 and lap {R - 2 - UNDERCUT_COVERS[-1]} here")
        ctx = make_context(self.model, self.facts, era, circuit, n=UNDERCUT_RACES)
        legal = allowed_compounds(fc, ctx.params)
        for c in (you["compound"], you["next"], them["compound"], them["next"]):
            if c.upper() not in legal:
                raise Illegal(f"{c.lower()} is not a tyre for this race; choose from {', '.join(legal).lower()}")
        fit = self.passing.get("fit")
        passing = self._passing(era, circuit)
        corr = self.passing.get("undercut_correction")
        correction = UndercutCorrection.from_dict(corr)
        car = lambda c, pit, pace: Car(c["compound"].upper(), int(c["age"]), c["next"].upper(), pit, pace)

        def one(you_pit, them_pit, d):
            try:
                r = two_car(ctx, car(you, you_pit, -pace_s), car(them, them_pit, 0.0), gap_s, lap, passing, seed=d,
                            correction=correction)
            except ValueError as e:
                raise Illegal(str(e)) from e
            return {"cover_laps": d, **r}
        local = fit["circuits"].get(era, {}).get(circuit) if fit else None
        return {"era": era, "circuit": circuit, "lap": lap, "gap_s": gap_s, "pace_s": pace_s,
                "needs_s": self.passing["needs"].get(era, {}).get(circuit),
                "passing": {"close_laps": local["close_laps"] if local else 0, "passes": local["passes"] if local else 0},
                "undercut": [one(lap, lap + d, d) for d in UNDERCUT_COVERS],
                "overcut": [one(lap + d, lap, d) for d in UNDERCUT_COVERS],
                "correction": corr, "check": self._undercut_check()}

    def _undercut_check(self) -> dict:
        """The backtest's held-out check of real undercuts when the build has one, else the passing stage's."""
        check = dict(self.passing.get("check", {}))
        if (self.backtest or {}).get("undercut_check", {}).get("n"):
            check["undercuts"] = self.backtest["undercut_check"]
        return check

    def _passing(self, era: str, circuit: str) -> Passing:
        fit = self.passing.get("fit")
        # Without a passing model (no close laps in the build) nobody passes on track.
        return Passing(*passing_params(fit, era, circuit)) if fit else Passing(-30.0, 0.0, 0.0)

    def _field(self, era: str, circuit: str, start: int, driver: Optional[str], pace_s: float):
        """The field you race from grid slot `start`: the other cars run the plans their drivers ran in the latest
        dry race here (quickest car, winner's plan) at the season's race pace. driver: take that driver's seat
        and pace; otherwise you are pace_s quicker than the field median."""
        fc = self._facts(era, circuit)
        ctx = make_context(self.model, self.facts, era, circuit, n=FIELD_RACES)
        seasons = sorted((k for k, v in self.pace_fits["seasons"].items() if v["era"] == era), key=int)
        drivers = self.pace_fits["seasons"][seasons[-1]]["drivers"] if seasons else []
        if drivers:
            most = max(d["races"] for d in drivers)
            drivers = [d for d in drivers if d["races"] >= most / 2]
        if driver and driver not in {d["driver"] for d in drivers}:
            raise NotFound(f"no race pace for {driver} in {era}")
        if drivers:
            if driver:
                you_pace = next(d["gap"] for d in drivers if d["driver"] == driver)
                others = [d["gap"] for d in drivers if d["driver"] != driver]
            else:
                gaps = sorted(d["gap"] for d in drivers)
                you_pace, others = -pace_s, gaps[:len(gaps) // 2] + gaps[len(gaps) // 2 + 1:]
        else:
            you_pace = -pace_s
        plans = [p for p in real_plans(self.laps, era, circuit) if not is_legal(p, fc, ctx.race_laps, ctx.params)]
        if not drivers:
            others = [0.0] * ((len(plans) or FIELD_CARS) - 1)
        others = np.asarray(others, float)
        if not 1 <= start <= len(others) + 1:
            raise Illegal(f"the grid slot must be between 1 and {len(others) + 1}")
        order = np.argsort(others, kind="stable")
        field_plans = [None] * len(others)
        for rank, i in enumerate(order):
            field_plans[i] = plans[rank % len(plans)] if plans else None
        race = self.laps[(self.laps.era == era) & (self.laps.circuit == circuit)] if plans else None
        sk = int(race.session_key.max()) if race is not None and len(race) else None
        about = {"era": era, "circuit": circuit, "start": start, "driver": driver,
                 "pace_s": round(float(-you_pace), 3), "cars": len(others) + 1,
                 "field": {"pace_from": int(seasons[-1]) if drivers else None,
                           "plans_from": {"session_key": sk, "plans": len(plans)} if plans else None}}
        return fc, ctx, you_pace, others, field_plans, about

    def field(self, era: str, circuit: str, plan: dict, start: int, driver: Optional[str] = None,
              pace_s: float = 0.0) -> dict:
        """Your plan raced against a full field from grid slot `start` (see _field)."""
        fc, ctx, you_pace, others, field_plans, about = self._field(era, circuit, start, driver, pace_s)
        you = self._strategy(fc, ctx, plan["compounds"], plan["pit_laps"])
        field_plans = [p or you for p in field_plans]
        r = field_race(ctx, you, you_pace, others, field_plans, start, self._passing(era, circuit), seed=0)
        return {**about, "plan": {"compounds": list(you.compounds), "pit_laps": list(you.pit_laps)}, **r,
                "field": about["field"]}

    def field_ranking(self, era: str, circuit: str, start: int, driver: Optional[str] = None,
                      pace_s: float = 0.0) -> dict:
        """The TRAFFIC_TOP quickest plans on an empty track, each raced against the same field from grid slot
        `start`, best finishing place first."""
        fc, ctx, you_pace, others, field_plans, about = self._field(era, circuit, start, driver, pace_s)
        top = self.optimize(era, circuit)["ranked"][:TRAFFIC_TOP]
        plans = [Strategy(tuple(x["compounds"]), tuple(x["pit_laps"])) for x in top]
        field_plans = [p or plans[0] for p in field_plans]
        ranked = traffic_ranking(ctx, plans, you_pace, others, field_plans, self._passing(era, circuit),
                                 start=start, seed=0)
        by_plan = {Strategy(tuple(x["compounds"]), tuple(x["pit_laps"])): (i + 1, x) for i, x in enumerate(top)}
        rows = []
        for r in ranked:
            i, x = by_plan[r["plan"]]
            rows.append({"label": x["label"], "compounds": x["compounds"], "pit_laps": x["pit_laps"],
                         "stops": x["stops"], "time_rank": i, "gap_to_best": x.get("gap_to_best", 0.0),
                         "position": r["position"], "traffic_loss_s": r["traffic_loss_s"]})
        return {**about, "ranked": rows}

    def pace(self, season: Optional[int] = None, era: Optional[str] = None) -> dict:
        """Team and driver race pace for one season (default: the latest of the era, or of all), with the era's
        held-out checks. seasons lists the seasons of that season's era."""
        fits = self.pace_fits["seasons"]
        seasons = sorted((s for s in fits if era is None or fits[s]["era"] == era), key=int)
        if season is None and not seasons:
            raise NotFound(f"no pace estimates for {era or 'this build'}")
        key = str(season) if season is not None else seasons[-1]
        if era is not None and key in fits and fits[key]["era"] != era and seasons:
            key = seasons[-1]          # a season from the other era (left in a link): the era wins, as in Replay
        if key not in fits:
            raise NotFound(f"no pace estimates for {season}; seasons: {', '.join(sorted(fits, key=int))}")
        fit = fits[key]
        same = sorted((s for s in fits if fits[s]["era"] == fit["era"]), key=int)
        return {"season": int(key), "seasons": [int(s) for s in same], **fit,
                "checks": self.pace_fits["checks"].get(fit["era"], {})}

    def report(self) -> dict:
        laps = self.laps
        metrics = {k: v for k, v in self.backtest.items() if k not in ("per_race", "excluded", "limitations")}
        return {"dataset": {"races": int(laps.session_key.nunique()), "laps": int(len(laps)),
                            "clean_laps": int(laps.clean.sum()), "seasons": sorted(int(s) for s in laps.season.unique()),
                            "circuits": int(laps.circuit.nunique())},
                "funnel": self.funnel.get("steps", []), "fuel_s_per_lap": self.model["fuel_s_per_lap"],
                "breakpoints": self.model.get("breakpoints", {}),
                "sc_lap_factor": self.model["sc_lap_factor"], "metrics": metrics,
                "excluded": self.backtest.get("excluded", []), "limitations": self.backtest.get("limitations", [])}


SIM_RACES = 2000
COMPARE_BINS = 30


def _periods(sc, vsc) -> List[dict]:
    """Runs of safety-car and virtual-safety-car laps as [{kind, first, last}] (1-based laps)."""
    out = []
    for kind, mask in (("SC", sc), ("VSC", vsc)):
        lap = 0
        while lap < len(mask):
            if mask[lap]:
                end = lap
                while end + 1 < len(mask) and mask[end + 1]:
                    end += 1
                out.append({"kind": kind, "first": lap + 1, "last": end + 1})
                lap = end + 1
            else:
                lap += 1
    return sorted(out, key=lambda p: p["first"])
