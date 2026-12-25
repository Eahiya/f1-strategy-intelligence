"""Offline pipeline: ingest → build → fit → backtest, writing artifacts.

Usage: python -m strategy_engine.pipeline [--stage ingest|build|fit|backtest|all] [--seasons 2023 2024 ...]
"""
import argparse
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Callable, List, Optional

import pandas as pd

from strategy_engine import config
from strategy_engine.data.build import build_lap_table, cleaning_funnel
from strategy_engine.data.circuits import apply_grades, circuit_facts, load_allocations
from strategy_engine.data.ingest import RaceRef, discover_races, download_race
from strategy_engine.data.openf1 import CachedClient
from strategy_engine.data.pirelli import scrape_allocations
from strategy_engine.model.degradation import fit_model

STAGES = ["ingest", "build", "fit", "pace", "passing", "backtest"]
EXTRA_STAGES = ["tracks"]   # run on request only: circuit outlines for the track map


def default_clients(name: str):
    if name == "openf1":
        return CachedClient(config.OPENF1_URL, config.RAW_DIR / "openf1", 0.4)
    if name == "jolpica":
        return CachedClient(config.JOLPICA_URL, config.RAW_DIR / "jolpica", 0.4)
    if name == "wikipedia":
        return CachedClient("https://en.wikipedia.org/w", config.RAW_DIR / "wikipedia", 3.0,
                            headers={"User-Agent": "f1-strategy-engine/1.0 (open-source research script)"})
    raise KeyError(name)


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=1, sort_keys=True, default=float))


def _log(msg: str) -> None:
    print(f"[pipeline] {msg}", flush=True)


def run(stages: List[str], seasons: List[int], client_factory: Optional[Callable] = None,
        artifact_dir: Optional[Path] = None, n_boot: int = 200, today: Optional[date] = None,
        workers: int = 1) -> None:
    clients = client_factory or default_clients
    out = Path(artifact_dir or config.ARTIFACT_DIR)
    out.mkdir(parents=True, exist_ok=True)
    today = today or date.today()

    if "ingest" in stages:
        openf1, jolpica = clients("openf1"), clients("jolpica")
        races = discover_races(openf1, jolpica, seasons, today)
        for s in seasons:
            _log(f"{s}: {sum(r.season == s for r in races)} races")
        for i, r in enumerate(races, 1):
            raw = download_race(openf1, jolpica, r)
            _log(f"[{i}/{len(races)}] {r.season} R{r.round} {r.circuit}: {len(raw.laps)} laps")
        _write_json(out / "races.json", [asdict(r) for r in races])
        alloc = scrape_allocations(races, clients("wikipedia"))
        alloc.to_csv(out / "pirelli_allocations.csv", index=False)
        _log(f"Pirelli allocations parsed for {len(alloc)} of {len(races)} races")

    if "build" in stages:
        openf1, jolpica = clients("openf1"), clients("jolpica")
        races = [RaceRef(**r) for r in json.loads((out / "races.json").read_text())]
        tables = [build_lap_table(r, download_race(openf1, jolpica, r), config.ERAS[r.season]) for r in races]
        laps = pd.concat([t for t in tables if len(t)], ignore_index=True)
        alloc = load_allocations(out / "pirelli_allocations.csv")
        laps = apply_grades(laps, alloc)
        laps.to_parquet(out / "laps.parquet", compression="zstd", index=False)
        _write_json(out / "funnel.json", {"total_laps": len(laps), "races": int(laps.session_key.nunique()),
                                          "steps": cleaning_funnel(laps)})
        _write_json(out / "circuits.json", circuit_facts(laps, alloc))
        _log(f"lap table: {len(laps)} laps, {int(laps.clean.sum())} clean")

    if "fit" in stages:
        laps = pd.read_parquet(out / "laps.parquet")
        facts = json.loads((out / "circuits.json").read_text())
        model = fit_model(laps, facts, n_boot=n_boot)
        _write_json(out / "model.json", model)
        _log(f"fuel effect: {model['fuel_s_per_lap']}")

    if "pace" in stages:
        from strategy_engine.model.pace import fit_pace
        laps = pd.read_parquet(out / "laps.parquet")
        pace = fit_pace(laps, json.loads((out / "model.json").read_text()))
        _write_json(out / "pace.json", pace)
        _log(f"team pace written for seasons {', '.join(pace['seasons'])}")

    if "passing" in stages:
        from strategy_engine.model.passing import build_passing
        laps = pd.read_parquet(out / "laps.parquet")
        passing = build_passing(laps, json.loads((out / "model.json").read_text()),
                                json.loads((out / "circuits.json").read_text()))
        _write_json(out / "passing.json", passing)
        _log(f"passing: {passing['check']['close_laps']} close laps, {passing['check']['undercuts'].get('n', 0)} undercuts")

    if "tracks" in stages:
        from strategy_engine.data.tracks import build_tracks
        tracks = build_tracks(clients("openf1"), pd.read_parquet(out / "laps.parquet"))
        _write_json(out / "tracks.json", tracks)
        _log(f"track outlines written for {len(tracks)} circuits")

    if "backtest" in stages:
        from strategy_engine.eval.backtest import run_backtest
        laps = pd.read_parquet(out / "laps.parquet")
        facts = json.loads((out / "circuits.json").read_text())
        _write_json(out / "backtest.json", run_backtest(laps, facts, n_boot=min(n_boot, 30), workers=workers))
        _log("backtest written")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="all", choices=STAGES + EXTRA_STAGES + ["all"])
    ap.add_argument("--seasons", nargs="+", type=int, default=config.SEASONS)
    ap.add_argument("--workers", type=int, default=4, help="parallel processes for the backtest")
    args = ap.parse_args(argv)
    run(STAGES if args.stage == "all" else [args.stage], args.seasons, workers=args.workers)


if __name__ == "__main__":
    main()
