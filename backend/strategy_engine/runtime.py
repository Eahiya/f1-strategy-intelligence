"""Runtime engine: loads pipeline artifacts once and answers API queries."""
import json
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd

from strategy_engine.config import DEFAULT_ERA, ERAS
from strategy_engine.eval.backtest import neutralised_periods, stint_deltas
from strategy_engine.sim.optimizer import allowed_compounds, is_legal, optimize, ranked_entry
from strategy_engine.sim.simulator import Strategy, compound_params, pool_key, draw_scenarios, make_context, simulate

MAX_POINTS = 400


class NotFound(KeyError):
    pass


class Illegal(ValueError):
    pass


def _read(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


class Engine:
    def __init__(self, laps, facts, model, backtest, funnel, races):
        self.laps, self.facts, self.model = laps, facts, model
        self.backtest, self.funnel, self.races_meta = backtest or {}, funnel or {}, races or []
        self._deltas = stint_deltas(laps, model["fuel_s_per_lap"]) if len(laps) else laps
        self._opt = lru_cache(maxsize=256)(self._optimize_uncached)

    @classmethod
    def load(cls, artifact_dir) -> "Engine":
        d = Path(artifact_dir)
        laps = pd.read_parquet(d / "laps.parquet")
        return cls(laps, _read(d / "circuits.json"), _read(d / "model.json"), _read(d / "backtest.json"),
                   _read(d / "funnel.json"), _read(d / "races.json"))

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
                        "sc_per_race": f["sc_per_race"], "vsc_per_race": f["vsc_per_race"],
                        "allocation": f["allocation"], "max_stint": f["max_stint"]})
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
        s = Strategy(tuple(c.upper() for c in compounds), tuple(int(p) for p in pit_laps))
        if list(s.pit_laps) != sorted(set(s.pit_laps)) or any(p < 1 or p >= ctx.race_laps for p in s.pit_laps):
            raise Illegal(f"pit laps must be increasing and between 1 and {ctx.race_laps - 1}")
        why = is_legal(s, fc, ctx.race_laps, ctx.params)
        if why:
            raise Illegal(why)
        best = self.optimize(era, circuit, sc_per_race, pit_loss_s)["ranked"][0]
        scen = draw_scenarios(ctx, self.model)
        mine = simulate(s, ctx, self.model, scen)
        opt = simulate(Strategy(tuple(best["compounds"]), tuple(best["pit_laps"])), ctx, self.model, scen)
        entry = ranked_entry(s, mine, best_mean=opt.total.mean())
        entry["rank_vs_optimal"] = {"gap_to_best": round(float(mine.total.mean() - opt.total.mean()), 3),
                                    "win_prob_vs_best": round(float((mine.total < opt.total).mean()), 4),
                                    "best_label": best["label"]}
        return entry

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
