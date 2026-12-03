"""Per-circuit facts derived from the lap table."""
from pathlib import Path

import numpy as np
import pandas as pd

from strategy_engine.config import DRY_COMPOUNDS

MIN_SC_STOPS = 5
MIN_STINTS_FOR_LOCAL = 8
LABEL_COLS = {"SOFT": "soft", "MEDIUM": "medium", "HARD": "hard"}


def load_allocations(path) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        return pd.DataFrame(columns=["season", "round", "circuit", "hard", "medium", "soft", "source_url"])
    return pd.read_csv(path)


def apply_grades(laps: pd.DataFrame, allocations: pd.DataFrame) -> pd.DataFrame:
    laps = laps.copy()
    laps["grade"] = None
    if allocations is None or allocations.empty:
        return laps
    alloc = allocations.set_index(["season", "round"])
    for (season, rnd), idx in laps.groupby(["season", "round"]).groups.items():
        if (season, rnd) not in alloc.index:
            continue
        row = alloc.loc[(season, rnd)]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        sub = laps.loc[idx, "compound"]
        laps.loc[idx, "grade"] = sub.map(lambda c: row[LABEL_COLS[c]] if c in LABEL_COLS else None)
    return laps


def _stints(laps: pd.DataFrame) -> pd.DataFrame:
    """One row per (race, driver, stint) with length and whether it was ended by a pit stop."""
    g = laps.groupby(["era", "circuit", "session_key", "driver", "stint"])
    st = g.agg(compound=("compound", "first"), first=("lap", "min"), last=("lap", "max"),
               race_laps=("race_laps", "first"), ended_by_pit=("pit_in", "max")).reset_index()
    st["length"] = st["last"] - st["first"] + 1
    return st


def _pit_losses(laps: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (sk, drv), d in laps.groupby(["session_key", "driver"]):
        d = d.set_index("lap")
        for lap in d.index[d.pit_in]:
            if lap + 1 not in d.index:
                continue
            in_t, out_t = d.at[lap, "lap_time"], d.at[lap + 1, "lap_time"]
            stint = d.at[lap, "stint"]
            ref = d[(d.stint == stint) & d.clean].lap_time
            if pd.isna(in_t) or pd.isna(out_t) or ref.empty:
                continue
            rows.append({"era": d.era.iloc[0], "circuit": d.circuit.iloc[0], "loss": in_t + out_t - 2 * ref.median(),
                         "under_sc": d.at[lap, "track_status"] in ("SC", "VSC")})
    return pd.DataFrame(rows, columns=["era", "circuit", "loss", "under_sc"])


def _deployments(laps: pd.DataFrame, label: str) -> pd.DataFrame:
    """Count runs of consecutive `label` laps per race, with their lengths."""
    rows = []
    per_race = laps.drop_duplicates(["session_key", "lap"])[["era", "circuit", "session_key", "lap", "track_status"]]
    for sk, d in per_race.sort_values("lap").groupby("session_key"):
        on = (d.track_status == label).to_numpy()
        lengths, run = [], 0
        for v in on:
            if v:
                run += 1
            elif run:
                lengths.append(run)
                run = 0
        if run:
            lengths.append(run)
        rows.append({"era": d.era.iloc[0], "circuit": d.circuit.iloc[0], "session_key": sk,
                     "count": len(lengths), "lengths": lengths})
    return pd.DataFrame(rows)


def _allocation(allocations, circuit, seasons):
    if allocations is None or allocations.empty:
        return None
    a = allocations[(allocations.circuit == circuit) & allocations.season.isin(seasons)]
    if a.empty:
        return None
    row = a.sort_values("season").iloc[-1]
    return {label: row[col] for label, col in LABEL_COLS.items()}


def circuit_facts(laps: pd.DataFrame, allocations: pd.DataFrame) -> dict:
    stints = _stints(laps)
    completed = stints[stints.ended_by_pit & stints.compound.isin(DRY_COMPOUNDS)]
    pits = _pit_losses(laps)
    sc, vsc = _deployments(laps, "SC"), _deployments(laps, "VSC")
    facts = {}
    for era, el in laps.groupby("era"):
        era_completed = completed[completed.era == era]
        era_p95 = {c: int(np.ceil(np.percentile(era_completed[era_completed.compound == c].length, 95)))
                   for c in DRY_COMPOUNDS if (era_completed.compound == c).any()}
        min_stint = max(5, int(np.percentile(era_completed.length, 5))) if len(era_completed) else 5
        era_pits = pits[pits.era == era]
        green, scp = era_pits[~era_pits.under_sc], era_pits[era_pits.under_sc]
        ratio = (scp.loss.median() / green.loss.median()) if len(scp) and len(green) else 0.5
        era_sc_len = [x for ls in sc[sc.era == era].lengths for x in ls]
        era_vsc_len = [x for ls in vsc[vsc.era == era].lengths for x in ls]
        facts[era] = {}
        for circuit, cl in el.groupby("circuit"):
            cs = era_completed[era_completed.circuit == circuit]
            max_stint = {}
            for c in DRY_COMPOUNDS:
                local = cs[cs.compound == c].length
                if len(local) >= MIN_STINTS_FOR_LOCAL:
                    max_stint[c] = int(np.ceil(np.percentile(local, 95)))
                elif c in era_p95:
                    max_stint[c] = era_p95[c]
            cp = era_pits[era_pits.circuit == circuit]
            cg, csc = cp[~cp.under_sc], cp[cp.under_sc]
            pit_loss = float(cg.loss.median()) if len(cg) else float(green.loss.median()) if len(green) else 22.0
            pit_loss_sc = float(csc.loss.median()) if len(csc) >= MIN_SC_STOPS else pit_loss * float(ratio)
            csc_runs, cvsc_runs = sc[(sc.era == era) & (sc.circuit == circuit)], vsc[(vsc.era == era) & (vsc.circuit == circuit)]
            sc_lens = [x for ls in csc_runs.lengths for x in ls] or era_sc_len
            vsc_lens = [x for ls in cvsc_runs.lengths for x in ls] or era_vsc_len
            first = cl.iloc[0]
            facts[era][circuit] = {
                "name": first.get("circuit_name", circuit), "country": first.get("country", ""),
                "race_laps": int(cl.groupby("session_key").race_laps.first().median()),
                "n_races": int(cl.session_key.nunique()),
                "pit_loss_s": round(pit_loss, 3), "pit_loss_sc_s": round(pit_loss_sc, 3),
                "sc_per_race": float(csc_runs["count"].mean()) if len(csc_runs) else 0.0,
                "vsc_per_race": float(cvsc_runs["count"].mean()) if len(cvsc_runs) else 0.0,
                "sc_mean_laps": float(np.mean(sc_lens)) if sc_lens else 4.0,
                "vsc_mean_laps": float(np.mean(vsc_lens)) if vsc_lens else 2.0,
                "allocation": _allocation(allocations, circuit, sorted(cl.season.unique())),
                "max_stint": max_stint, "min_stint": min_stint,
            }
    return facts
