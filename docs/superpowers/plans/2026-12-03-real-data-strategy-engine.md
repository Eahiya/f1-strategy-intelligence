# Real-Data Strategy Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the synthetic-data strategy core with a pipeline fitted on real 2023–2026 OpenF1 race data (dataset → tire/pace model → Monte Carlo simulator → optimizer → backtest), served by a `/api/v2` FastAPI router and a four-screen React UI.

**Architecture:** A new self-contained Python package `backend/strategy_engine/` with an offline pipeline (`python -m strategy_engine.pipeline`) that ingests and caches OpenF1/Jolpica data, writes artifacts (`laps.parquet`, `circuits.json`, `model.json`, `backtest.json`) into `backend/strategy_engine/artifacts/` (committed), and a runtime part that loads those artifacts in seconds. The React app gets a new `src/v2/` shell as the default route; the old dashboard moves to `/legacy`.

**Tech Stack:** Python 3.11, pandas 2.2, numpy 1.26, scikit-learn 1.4, LightGBM 4.3, pyarrow (new), httpx 0.26, FastAPI 0.109, pytest 8; React 18, react-router 7, Recharts 2, Tailwind 3.

**Spec:** `docs/superpowers/specs/2026-12-03-real-data-strategy-engine-design.md`

## Global Constraints

- Python **3.11** venv at `backend/venv` (`uv venv -p 3.11 venv`); new engine code must not import torch.
- Data sources: `https://api.openf1.org/v1` (laps, stints, pit, race_control, weather, drivers, sessions) and `https://api.jolpi.ca/ergast/f1` (results). FastF1 is not used (F1 live-timing archive returns 401).
- Seasons ingested: **2023, 2024, 2025, 2026**, `session_name == "Race"` only (no sprints), skip `is_cancelled` and sessions whose `date_end` is in the future.
- Eras: `"2023-2025"` for seasons 2023–2025, `"2026"` for 2026. Tire parameters are never pooled across eras. Default era in API/UI is `"2026"`.
- Raw API responses are cached under `backend/data/raw/openf1/` and `backend/data/raw/jolpica/` (gitignored). Committed artifacts total **< 20 MB**.
- No number shown in the v2 UI may be hard-coded, random or synthetic; every value comes from an artifact or an API response.
- Explanation text is built only from computed quantities.
- The backend must serve `/api/v2/*` within **5 s** of process start. Plan decision (refines spec §7.5): legacy model init runs in a background thread instead of being disabled, so `/legacy` keeps working; `LEGACY_ENGINE=off` skips it.
- Old endpoints are not removed.
- Commit after every task; push to `claude/awesome-bohr-va31ep`. Commit trailer per repo session instructions.

## Review Focus

1. **A circuit with little or no data for a compound in an era** (e.g. a new 2026 circuit, or no soft stints): the optimizer must still return legal strategies using pooled parameters, and never a strategy with a compound the circuit's allocation lacks. → test in Task 6 (`test_sparse_circuit_falls_back_to_pooled`) and Task 7 (`test_only_allocated_compounds_used`).
2. **Races with red flags, wet running or missing OpenF1 laps** (lap_duration null): must be excluded from fitting with the reason counted, not crash the build. → Task 3 (`test_wet_and_red_flag_races_excluded`, `test_null_lap_durations_dropped`).
3. **Override sliders at extremes** (SC rate 0 or very high, pit loss 0 or 60 s): optimizer still returns a ranked list, and more stops win as pit loss → 0. → Task 7 (`test_zero_pit_loss_prefers_more_stops`), Task 10 (`test_optimize_rejects_out_of_range_overrides` with 422 outside SC 0–3 events/race, pit loss 5–60 s).
4. **Unknown circuit id / season / round in API calls** → 404 with a message, not 500. → Task 10 (`test_unknown_circuit_404`, `test_unknown_race_404`).
5. **Backend unreachable or slow from the UI** → each v2 screen shows a loading state, then an error state with retry; never a blank chart or `NaN`. → Task 11 (`ErrorState`, checked in Task 11 Step 3) and the Task 14 smoke script.

---

## File Structure

```
backend/
  requirements.txt                      (modify: add pyarrow==15.0.0)
  strategy_engine/
    __init__.py
    config.py                           paths, eras, constants (ERAS, ARTIFACT_DIR, RAW_DIR)
    data/
      openf1.py                         cached, rate-limited HTTP client for OpenF1 + Jolpica
      ingest.py                         session discovery + raw download per race
      build.py                          raw → lap table, track status, cleaning funnel
      circuits.py                       per-circuit facts (pit loss, SC/VSC rates, stint limits)
      pirelli_allocations.csv           season,round,circuit,hard,medium,soft,source_url
    model/
      fuel.py                           fuel-effect estimation + correction
      degradation.py                    per-race fits, breakpoint search, EB pooling, bootstrap
      lgbm.py                           LightGBM challenger
    sim/
      simulator.py                      vectorised Monte Carlo with common random numbers
      optimizer.py                      strategy enumeration, legality, ranking
      explain.py                        number-driven explanation text
    eval/
      backtest.py                       leave-one-race-out evaluation + baselines
    pipeline.py                         CLI: ingest → build → fit → backtest → artifacts
    runtime.py                          Engine: loads artifacts once, exposes query methods
    api.py                              FastAPI APIRouter prefix /api/v2
    artifacts/                          laps.parquet, circuits.json, model.json, backtest.json
    tests/
      conftest.py                       synthetic fixture race generator with known params
      test_*.py
  app/main.py                           (modify: include router, background legacy init)
frontend/src/
  App.jsx                               (modify: routes "/" → v2 shell, "/legacy" → old app)
  v2/
    api.js                              fetch wrappers for /api/v2
    theme.js                            compound colours, formatters
    components/                         AppShell, Card, LoadingState, ErrorState, StintBar,
                                        DistributionChart, DegradationChart, StatTile
    pages/StrategyLab.jsx, TireModel.jsx, RaceReplay.jsx, ModelReport.jsx
  scripts/smoke.mjs                     Playwright smoke: every screen, no placeholders
.github/workflows/engine.yml            engine tests + frontend build
docs/METHODOLOGY.md, README.md, docs/archive/
```

Shared data contracts (used across tasks):

- **Lap table columns** (`laps.parquet`): `season:int, round:int, era:str, circuit:str, session_key:int, driver:str (acronym), team:str, lap:int, lap_time:float|NaN (s), compound:str (SOFT/MEDIUM/HARD/INTERMEDIATE/WET), grade:str|None (C1..C6), stint:int, tire_age:int, pit_in:bool, pit_out:bool, track_status:str (GREEN/SC/VSC/RED), rainfall:bool, track_temp:float, race_laps:int, finish_pos:int|None, clean:bool, drop_reason:str|None`.
- **Circuit facts** (`circuits.json`): `{ "<era>": { "<circuit>": { name, country, race_laps, n_races, pit_loss_s, pit_loss_sc_s, sc_per_race, vsc_per_race, sc_mean_laps, vsc_mean_laps, allocation: {SOFT: "C5", MEDIUM: "C4", HARD: "C3"} | null, max_stint: {SOFT:int, MEDIUM:int, HARD:int}, min_stint: int } } }`.
- **Model** (`model.json`): `{ fuel_s_per_lap: {era: float}, global: {era: {grade_or_label: DegParams}}, circuits: {era: {circuit: {compound_label: DegParams + {weight_local: float, n_stints: int}}}}, residual_sd: {era: {circuit: float}}, sc_lap_factor: float, vsc_lap_factor: float, base_lap: {era: {circuit: float}}, bootstrap: {era: {circuit: {compound_label: [[offset,b1,b2], ...]}}} }` where `DegParams = {offset: float, b1: float, b2: float, breakpoint: int}`; model lap time for green running is `base_lap + offset + b1*age + b2*max(0, age - breakpoint) + fuel_s_per_lap*laps_remaining`.

---

### Task 1: Package scaffold and cached OpenF1/Jolpica client

**Files:**
- Create: `backend/strategy_engine/__init__.py`, `config.py`, `data/__init__.py`, `data/openf1.py`, `tests/__init__.py`, `tests/conftest.py`, `tests/test_openf1_client.py`
- Modify: `backend/requirements.txt` (add `pyarrow==15.0.0`), `.gitignore` (add `backend/data/raw/`)

**Interfaces:**
- Produces: `config.ERAS: dict[int, str]` (`{2023:"2023-2025",2024:"2023-2025",2025:"2023-2025",2026:"2026"}`), `config.SEASONS = [2023,2024,2025,2026]`, `config.ARTIFACT_DIR: Path`, `config.RAW_DIR: Path`.
- Produces: `class CachedClient(base_url: str, cache_dir: Path, min_interval_s: float = 0.4, transport: httpx.BaseTransport | None = None)` with `get_json(path: str, params: dict) -> list | dict`. Cache key = path + sorted params, stored as JSON file; OpenF1's `{"detail": "No results found."}` is cached and returned as `[]`. Retries 429/5xx up to 5 times with exponential backoff (base 1 s).

- [ ] **Step 1: Write failing tests** in `tests/test_openf1_client.py` using `httpx.MockTransport`:
  - `test_second_call_served_from_cache`: two identical calls → transport hit once; result equal.
  - `test_no_results_returns_empty_list`: transport returns `{"detail":"No results found."}` with 404 → `[]`.
  - `test_retries_on_429_then_succeeds`: 429, 429, 200 → returns body; 3 transport calls (patch `time.sleep`).
  - `test_gives_up_after_5_retries`: always 500 → raises `httpx.HTTPStatusError`.
- [ ] **Step 2:** Run `cd backend && venv/bin/pytest strategy_engine/tests/test_openf1_client.py -v` → FAIL (import error).
- [ ] **Step 3:** Implement `config.py` and `CachedClient`.
- [ ] **Step 4:** Run the same command → 4 passed.
- [ ] **Step 5:** `venv/bin/pip install pyarrow==15.0.0`; commit `feat(engine): scaffold strategy_engine with cached OpenF1 client`.

### Task 2: Race discovery and raw ingest

**Files:**
- Create: `backend/strategy_engine/data/ingest.py`, `tests/test_ingest.py`

**Interfaces:**
- Consumes: `CachedClient`.
- Produces: `@dataclass RaceRef(season:int, round:int, session_key:int, meeting_key:int, circuit:str, circuit_name:str, country:str, date:str)`; `discover_races(openf1: CachedClient, jolpica: CachedClient, seasons: list[int], today: date) -> list[RaceRef]`; `download_race(openf1, jolpica, ref: RaceRef) -> RawRace` where `RawRace` is a dataclass of lists: `laps, stints, pit, race_control, weather, drivers, results` (results from Jolpica `/{season}/{round}/results.json`, `limit=100`).
- `circuit` = slug of OpenF1 `circuit_short_name` (lowercase, spaces/punctuation → `-`, e.g. `"monte-carlo"`, `"yas-marina-circuit"`). `round` = Jolpica round matched by race date (`date_start[:10]` equals Jolpica `date`, ±1 day).

- [ ] **Step 1: Write failing tests** with a fake client (dict of canned responses):
  - `test_discover_skips_cancelled_and_future_sessions`: 3 sessions (one `is_cancelled`, one `date_end` after `today`) → 1 `RaceRef`.
  - `test_round_matched_by_date`: OpenF1 date `2024-09-01` → Jolpica round `16`.
  - `test_circuit_slug`: `"Monte Carlo"` → `"monte-carlo"`, `"Yas Marina Circuit"` → `"yas-marina-circuit"`.
  - `test_download_race_requests_all_endpoints`: fake client records `laps, stints, pit, race_control, weather, drivers` with `session_key` and Jolpica results path.
- [ ] **Step 2:** Run `venv/bin/pytest strategy_engine/tests/test_ingest.py -v` → FAIL.
- [ ] **Step 3:** Implement `discover_races` and `download_race`.
- [ ] **Step 4:** Run → 4 passed.
- [ ] **Step 5:** Commit `feat(engine): discover races and download raw OpenF1/Jolpica data`.

### Task 3: Lap table, track status and cleaning funnel

**Files:**
- Create: `backend/strategy_engine/data/build.py`, `tests/test_build.py`; extend `tests/conftest.py` with `make_raw_race(...) -> RawRace` fixture factory (laps for 3 drivers × N laps, configurable stints, pit laps, SC window, rainfall, null lap durations).

**Interfaces:**
- Consumes: `RaceRef`, `RawRace`.
- Produces: `build_lap_table(ref: RaceRef, raw: RawRace, era: str) -> pd.DataFrame` with the lap-table columns above; `cleaning_funnel(df: pd.DataFrame) -> list[dict]` → ordered `[{"step": str, "removed": int, "remaining": int}]`.
- Track status: a lap is `SC` from the lap of `"SAFETY CAR DEPLOYED"` through the lap of `"SAFETY CAR IN THIS LAP"` inclusive; `VSC` from `"VIRTUAL SAFETY CAR DEPLOYED"` through `"VIRTUAL SAFETY CAR ENDING"`; `RED` for laps with a race_control `flag == "RED"` message and the following lap. Tire age = `tyre_age_at_start + (lap - lap_start)`. `pit_in` = lap equals a `pit.lap_number` for that driver; `pit_out` = first lap of stints ≥ 2. `rainfall` = any weather sample with `rainfall > 0` during the race; `track_temp` = race median.
- Cleaning order and `drop_reason` values: `"lap1"`, `"pit_in"`, `"pit_out"`, `"null_time"`, `"track_status"` (not GREEN), `"wet_compound"`, `"wet_race"` (whole race when rainfall or any INTERMEDIATE/WET used), `"outlier"` (> 1.07 × the driver's stint median of remaining laps). `clean = drop_reason is None`.

- [ ] **Step 1: Write failing tests:**
  - `test_tire_age_accounts_for_used_tyres`: stint with `tyre_age_at_start=3`, lap_start 1 → age at lap 5 is 7.
  - `test_sc_window_marks_laps`: deployed lap 7, in-this-lap 9 → laps 7,8,9 `SC`; lap 10 `GREEN`.
  - `test_wet_and_red_flag_races_excluded`: race with rainfall → all rows `drop_reason=="wet_race"`; RED flag on lap 20 → laps 20,21 `track_status=="RED"` and not clean.
  - `test_null_lap_durations_dropped`: null `lap_duration` → `drop_reason=="null_time"`, no exception.
  - `test_outlier_removed`: one lap +10 s in a stint of 82 s laps → `"outlier"`.
  - `test_funnel_counts_sum`: `removed` values + final `remaining` == total rows.
- [ ] **Step 2:** Run `venv/bin/pytest strategy_engine/tests/test_build.py -v` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → 6 passed.
- [ ] **Step 5:** Commit `feat(engine): build cleaned lap table with track status`.

### Task 4: Circuit facts and Pirelli allocation table

**Files:**
- Create: `backend/strategy_engine/data/circuits.py`, `data/pirelli_allocations.csv`, `tests/test_circuits.py`

**Interfaces:**
- Consumes: lap table.
- Produces: `circuit_facts(laps: pd.DataFrame, allocations: pd.DataFrame) -> dict` in the `circuits.json` shape; `load_allocations(path) -> pd.DataFrame`; `apply_grades(laps, allocations) -> pd.DataFrame` (fills `grade`, `None` when the race has no row).
- Pit loss per stop = (in-lap time + out-lap time) − 2 × median clean lap time of that driver's stint before the stop; `pit_loss_s` = median over GREEN stops in that circuit+era; `pit_loss_sc_s` = median over stops whose in-lap is SC/VSC, falling back to `pit_loss_s × era-wide median ratio` when < 5 such stops. `sc_per_race` / `vsc_per_race` = mean count of deployments per race; `sc_mean_laps` = mean SC length in laps (era-wide when the circuit has none). `max_stint[compound]` = 95th percentile of completed (non-final-lap-ended) stint lengths for that compound at that circuit+era, falling back to the era-wide value when < 8 stints. `min_stint` = max(5, era-wide 5th percentile).
- `pirelli_allocations.csv` columns: `season,round,circuit,hard,medium,soft,source_url`. Compile from Pirelli's per-race press releases using the `web-fetch` agent (one fetch per season's allocation list where available). Rows that cannot be verified from a fetched source are left out (the race then uses label-only pooling); never fill from memory.

- [ ] **Step 1: Write failing tests** (fixture lap tables):
  - `test_pit_loss_from_in_out_laps`: in-lap 105 s, out-lap 101 s, stint median 82 s → 42 s.
  - `test_sc_rate_per_race`: 2 races, 3 SC deployments → `sc_per_race == 1.5`.
  - `test_max_stint_falls_back_when_sparse`: 3 HARD stints at circuit → era-wide p95.
  - `test_grades_applied_and_missing_is_none`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement + compile CSV. **Step 4:** Run → 4 passed.
- [ ] **Step 5:** Commit `feat(engine): derive circuit facts and add Pirelli allocations`.

### Task 5: Fuel correction and degradation model with pooling

**Files:**
- Create: `backend/strategy_engine/model/__init__.py`, `model/fuel.py`, `model/degradation.py`, `tests/test_degradation.py`; extend `conftest.py` with `make_lap_table(params, n_races, seed) -> pd.DataFrame` that generates clean laps from known `DegParams`, fuel effect, driver offsets and noise.

**Interfaces:**
- Consumes: clean lap table, circuit facts.
- Produces: `estimate_fuel_effect(laps) -> float` (s/lap); `fit_race(laps_one_race, fuel: float, breakpoints: dict[str,int]) -> RaceFit` (`driver_offset: dict[str,float]`, per-compound `DegParams`, `n_stints`, `residual_sd`); `fit_model(laps, facts, exclude_session: int | None = None, n_boot: int = 200, seed: int = 0) -> dict` returning the `model.json` shape.
- Method: per race, OLS of fuel-corrected time on driver fixed effects + per-compound `[1, age, max(0, age−bp)]` (one compound's offset is the reference, 0). Fuel effect: per era, the same regression with an added `laps_remaining` term on races where ≥ 3 drivers pitted on different laps; take the median across races; raise `ValueError` if outside `[0.02, 0.12]`. Breakpoint per (era, grade-or-label): grid 8..45 step 1 minimising pooled SSE; per-circuit breakpoint uses the global one. Circuit parameters = n-stint-weighted mean of race fits in that era; pooled toward era-global with `w = tau² / (tau² + se²)`, `tau²` = between-circuit variance (method of moments, floor 0), `se²` = circuit estimate's sampling variance. `base_lap` = median driver offset of the top-10 finishers. Bootstrap: resample races within circuit+era, refit, store `n_boot` parameter triples.

- [ ] **Step 1: Write failing tests:**
  - `test_fuel_effect_recovered`: generated with 0.06 s/lap → estimate within ±0.01.
  - `test_deg_params_recovered`: b1=0.05, b2=0.25, bp=20 → b1 ±0.015, b2 ±0.06, bp ±3.
  - `test_sparse_circuit_falls_back_to_pooled`: circuit with 2 stints of SOFT → `weight_local < 0.3` and params within 20 % of global.
  - `test_exclude_session_removes_race`: fit with `exclude_session` → that race's laps not used (n_stints drops).
  - `test_bootstrap_shape`: `len(bootstrap[era][circuit]["MEDIUM"]) == n_boot`.
- [ ] **Step 2:** Run `venv/bin/pytest strategy_engine/tests/test_degradation.py -v` → FAIL.
- [ ] **Step 3:** Implement. **Step 4:** Run → 5 passed.
- [ ] **Step 5:** Commit `feat(engine): fuel-corrected pooled degradation model`.

### Task 6: Monte Carlo simulator

**Files:**
- Create: `backend/strategy_engine/sim/__init__.py`, `sim/simulator.py`, `tests/test_simulator.py`

**Interfaces:**
- Consumes: `model.json` dict, `circuits.json` dict.
- Produces: `@dataclass Strategy(compounds: tuple[str,...], pit_laps: tuple[int,...])`; `@dataclass SimContext(era, circuit, race_laps, n, seed, sc_per_race, pit_loss_s)` built by `make_context(model, facts, era, circuit, n=2000, seed=0, sc_override=None, pit_loss_override=None)`; `draw_scenarios(ctx, model) -> Scenarios` (param draws index into bootstrap, noise `(n, race_laps)`, SC/VSC lap masks `(n, race_laps)`); `simulate(strategy, ctx, model, scenarios) -> SimResult(total: np.ndarray[n], lap_mean: np.ndarray[race_laps])`.
- SC model: deployments per race ~ Poisson(`sc_per_race`), start lap uniform over `[2, race_laps-3]`, length `round(sc_mean_laps)`; same for VSC. SC laps take `lap × sc_lap_factor`; a stop whose in-lap is SC/VSC costs `pit_loss_sc_s` instead of `pit_loss_s`. All strategies evaluated on one `Scenarios` (common random numbers).
- When a compound has no circuit params, use era-global params for its grade (or label if no grade).

- [ ] **Step 1: Write failing tests:**
  - `test_deterministic_with_seed`: same seed → identical totals.
  - `test_total_equals_sum_of_laps_plus_pit_loss` with `sc_per_race=0`, zero noise model.
  - `test_sc_lowers_cost_of_stopping_under_sc`: forced SC on lap 20 → strategy pitting on 20 is faster than pitting on 15 by ≈ `pit_loss_s - pit_loss_sc_s`.
  - `test_sparse_circuit_falls_back_to_pooled`: compound missing at circuit → runs, uses global params.
  - `test_runtime_under_one_second`: 50 strategies × n=2000 at 70 laps < 1.0 s.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement (numpy only). **Step 4:** Run → 5 passed.
- [ ] **Step 5:** Commit `feat(engine): vectorised Monte Carlo race simulator`.

### Task 7: Optimizer and explanations

**Files:**
- Create: `backend/strategy_engine/sim/optimizer.py`, `sim/explain.py`, `tests/test_optimizer.py`, `tests/test_explain.py`

**Interfaces:**
- Consumes: simulator.
- Produces: `enumerate_strategies(facts_circuit: dict, race_laps: int, max_stops: int = 3, step: int = 2) -> list[Strategy]`; `optimize(model, facts, era, circuit, sc_override=None, pit_loss_override=None, seed=0) -> OptimizeResult` with `ranked: list[RankedStrategy]` (top 10), each `{strategy, mean, p10, p50, p90, gap_to_best, win_prob_vs_next, histogram: {edges: list[float], counts: list[int]}, lap_mean: list[float]}`, plus `inputs: {pit_loss_s, sc_per_race, deg: {compound: DegParams}}`, `explanation: str`; `explain(result: OptimizeResult) -> str`.
- Legality: ≥ 2 distinct dry compounds; only compounds in the circuit allocation's labels (SOFT/MEDIUM/HARD); each stint between `min_stint` and `max_stint[compound]`. Search: coarse pass n=300, keep top 20 per stop count, refine ±1/±2 laps around each with n=2000, then rank by mean. `win_prob_vs_next` = fraction of paired samples where this total < next-ranked total.
- Explanation template (all numbers from `result`): winner and margin (`"{label} wins by {gap:.1f} s on average and is fastest in {p:.0%} of simulations."`), the stop-count trade-off (`"Each extra stop costs {pit_loss:.1f} s of pit loss; fresh {compound} tyres here gain about {gain:.1f} s over a {n}-lap stint ({b1:.3f} s/lap degradation)."`), SC sensitivity (`"With {sc:.1f} safety cars per race on average, a stop under SC costs {sc_loss:.1f} s."`).

- [ ] **Step 1: Write failing tests:**
  - `test_strategies_are_legal`: every enumerated strategy has ≥2 distinct compounds and stint lengths within bounds.
  - `test_only_allocated_compounds_used`: allocation without SOFT → no SOFT stints.
  - `test_high_pit_loss_low_deg_prefers_one_stop`: pit loss 30 s, b1 0.02 → best has 1 stop.
  - `test_zero_pit_loss_prefers_more_stops`: pit loss 0, b1 0.15 → best has ≥ 2 stops.
  - `test_ranked_sorted_and_gap_nonnegative`.
  - `test_explanation_numbers_match_result` (in `test_explain.py`): every number in the text appears (formatted) in `result` fields; text never contains "lap {race_laps}" as a degradation lap.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → 6 passed.
- [ ] **Step 5:** Commit `feat(engine): strategy optimizer with data-driven explanations`.

### Task 8: Pipeline run on real data and artifacts

**Files:**
- Create: `backend/strategy_engine/pipeline.py`, `strategy_engine/artifacts/` (generated, committed), `tests/test_pipeline.py`

**Interfaces:**
- Produces: CLI `python -m strategy_engine.pipeline [--stage ingest|build|fit|backtest|all] [--seasons 2023 2024 2025 2026]`; writes `laps.parquet` (zstd), `circuits.json`, `model.json`, `funnel.json`, later `backtest.json`. Function `run(stages, seasons, client_factory=None) -> None`.

- [ ] **Step 1: Write failing test** `test_pipeline_end_to_end_on_fake_client`: fake clients with 2 synthetic races → all four artifact files written to a tmp `ARTIFACT_DIR`; `model.json` has `fuel_s_per_lap`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Run for real: `cd backend && venv/bin/python -m strategy_engine.pipeline --stage all` (expect ~700 requests; resumable). Expected: prints race count per season (≈ 22–25 each), funnel, fuel effect within [0.02, 0.12].
- [ ] **Step 6:** Sanity check: in a Python shell run `optimize` for `monza` and `monte-carlo` in era `2023-2025`; expect best = 1 stop at both. If not, investigate the fit (do not override); record findings for the Model Report.
- [ ] **Step 7:** `du -sh strategy_engine/artifacts` < 20 MB. Commit `feat(engine): build real-data artifacts for 2023–2026`.

### Task 9: Backtest, baselines and LightGBM challenger

**Files:**
- Create: `backend/strategy_engine/eval/__init__.py`, `eval/backtest.py`, `model/lgbm.py`, `tests/test_backtest.py`

**Interfaces:**
- Consumes: lap table, `fit_model(exclude_session=...)`, `optimize`.
- Produces: `run_backtest(laps, facts, allocations) -> dict` written to `backtest.json`: `{ lap_delta: {model: {mae, rmse}, baseline_mean: {...}, baseline_linear: {...}, lgbm: {...}}, stop_count: {accuracy, confusion: [[...]], labels: [1,2,3]}, pit_window: {mae_laps, median_laps}, calibration: {inside_p10_p90: float, n: int}, per_race: [{season, round, circuit, name, recommended: {...}, actual_top10: [{driver, team, finish_pos, stints: [{compound, laps}]}], lap_mae, stop_match: bool}] , limitations: [str] }`.
- Lap-delta target (no leakage): within each held-out clean stint, predict `lap_time[k] − lap_time[first clean lap]` (fuel-corrected). Baselines: `baseline_mean` predicts 0; `baseline_linear` = era-global linear slope per compound with no cliff or pooling. LightGBM features: `era, circuit, compound, grade, tire_age, laps_remaining, track_temp` on the same target, trained leave-one-race-out by season blocks (train on other seasons' races + other races of same season).
- Stop count: recommended stops vs the mode of actual stop counts among top-10 finishers that finished on the lead lap. Pit window: |recommended first-stop lap − median actual first-stop lap of those drivers|. Calibration: for each of those drivers' actual strategy, simulate with `base_lap` replaced by that driver's held-out-race offset; actual race time (sum of their lap times) inside simulated p10–p90; races with RED status excluded.
- `limitations` lists any race where the recommended stop count differs and the circuit's median actual first stop lap, plus fixed text items computed from data (e.g. `"{n} of {m} races excluded as wet"`).
- `fit_model` used in LORO must reuse cached per-race fits (only pooling recomputed) so the full backtest runs < 10 min.

- [ ] **Step 1: Write failing tests** on synthetic fixture data:
  - `test_model_beats_baselines_on_synthetic`: model lap-delta MAE < both baselines.
  - `test_no_leakage_target_race_excluded`: spy on `fit_model` → called with `exclude_session` equal to each evaluated race.
  - `test_stop_count_confusion_sums_to_n`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → 3 passed.
- [ ] **Step 5:** `venv/bin/python -m strategy_engine.pipeline --stage backtest`; inspect `backtest.json`. If the model does not beat both baselines on lap-delta MAE, do one bounded improvement iteration (e.g. breakpoint per circuit, temperature term) and rerun; then accept results as they are.
- [ ] **Step 6:** Commit `feat(engine): leave-one-race-out backtest with baselines and LightGBM`.

### Task 10: Runtime engine and `/api/v2` router

**Files:**
- Create: `backend/strategy_engine/runtime.py`, `strategy_engine/api.py`, `tests/test_api.py`
- Modify: `backend/app/main.py` — `app.include_router(v2_router)` next to line 86; change `startup_event` (line 329) to load `Engine` synchronously and run `initialize_models()` in a `threading.Thread(daemon=True)` unless env `LEGACY_ENGINE=off`. Add `ALLOWED_ORIGINS` unchanged.

**Interfaces:**
- Produces: `class Engine` with `Engine.load(artifact_dir) -> Engine`, methods `circuits(era)`, `degradation(era, circuit)`, `optimize(era, circuit, sc_override, pit_loss_override)`, `simulate(era, circuit, strategy)`, `races(era)`, `replay(season, round)`, `report()`. Module-level `get_engine()` dependency (cached singleton).
- Endpoints (all JSON, prefix `/api/v2`):
  - `GET /eras` → `{eras: ["2026","2023-2025"], default: "2026"}`
  - `GET /circuits?era=` → `[{id, name, country, race_laps, n_races, pit_loss_s, sc_per_race, allocation}]` sorted by name.
  - `GET /circuits/{id}/degradation?era=` → `{circuit, era, compounds: {LABEL: {params: DegParams, weight_local, n_stints, curve: [{age, mean, p10, p90}], points: [{age, delta}] (≤ 400 sampled clean fuel-corrected deltas)}}}`
  - `POST /strategy/optimize` body `{era, circuit, sc_per_race?: 0..3, pit_loss_s?: 5..60}` → `OptimizeResult` as JSON.
  - `POST /strategy/simulate` body `{era, circuit, compounds: [str], pit_laps: [int]}` → one `RankedStrategy` plus `rank_vs_optimal: {gap_to_best, win_prob_vs_best}`; 422 if illegal (message says which rule).
  - `GET /races?era=` → `[{season, round, circuit, name, date, excluded_reason|null}]`
  - `GET /races/{season}/{round}/replay` → the `per_race` backtest entry + recommended strategy.
  - `GET /model/report` → `{dataset: {races, laps, clean_laps, seasons}, funnel, fuel_s_per_lap, metrics: backtest minus per_race, limitations}`
- Errors: unknown era/circuit/race → 404 `{"detail": "..."}`; overrides out of range → 422.

- [ ] **Step 1: Write failing tests** (`fastapi.testclient`, `Engine` loaded from small fixture artifacts generated in `conftest.py` by running the pipeline on the fake client):
  - `test_circuits_list`, `test_degradation_curve_has_bands`, `test_optimize_returns_ranked`, `test_simulate_illegal_strategy_422`, `test_optimize_rejects_out_of_range_overrides`, `test_unknown_circuit_404`, `test_unknown_race_404`, `test_report_has_metrics`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement router + main.py changes. **Step 4:** Run → 8 passed.
- [ ] **Step 5:** Boot check: `LEGACY_ENGINE=off venv/bin/uvicorn app.main:app --port 8001 &` then within 5 s `curl -s localhost:8001/api/v2/circuits?era=2026 | head -c 300` returns a non-empty list. Also boot without the flag and confirm `/api/v2/eras` answers within 5 s while legacy init continues.
- [ ] **Step 6:** Commit `feat(api): add /api/v2 router backed by real-data engine`.

### Task 11: Frontend shell, API client and Strategy Lab

**Files:**
- Create: `frontend/src/v2/api.js`, `v2/theme.js`, `v2/components/{AppShell,Card,LoadingState,ErrorState,StatTile,StintBar,DistributionChart}.jsx`, `v2/pages/StrategyLab.jsx`
- Modify: `frontend/src/App.jsx` — routes: `/` redirects to `/lab`; `/lab`, `/tires`, `/replay`, `/report` render `AppShell` with the page; `/legacy/*` renders the existing provider tree + `DashboardWithNav` (providers move inside the legacy route so they don't run on v2 screens).

**Interfaces:**
- Produces (`api.js`): `getEras()`, `getCircuits(era)`, `getDegradation(era, id)`, `optimize({era, circuit, sc_per_race, pit_loss_s})`, `simulateStrategy({era, circuit, compounds, pit_laps})`, `getRaces(era)`, `getReplay(season, round)`, `getReport()`; base URL `process.env.REACT_APP_API_URL || 'http://localhost:8000'`; each throws `Error(detail)` on non-2xx.
- `theme.js`: `COMPOUND_COLORS = {SOFT:'#FF3333', MEDIUM:'#FFD12E', HARD:'#F0F0EC', INTERMEDIATE:'#43B02A', WET:'#0067AD'}`, `formatRaceTime(s) -> "1:21:34.2"`, `formatGap(s) -> "+6.2 s"`, `formatPct`.
- `useAsync(fn, deps) -> {data, error, loading, retry}` hook in `v2/api.js`.
- AppShell: left nav (Strategy Lab, Tire Model, Race Replay, Model Report), era selector (from `getEras`, stored in URL `?era=`), footer line "Data: OpenF1 & Jolpica · {seasons}".
- Strategy Lab layout: circuit picker (searchable list from `getCircuits`) and two sliders (SC/race 0–3 step 0.1, pit loss 5–60 s; defaults = circuit facts, "reset to measured" button); top-3 strategy cards (StintBar, mean race time, gap, win %, p10–p90); DistributionChart (Recharts `AreaChart` of the three histograms, shared x axis in seconds relative to best mean); lap-trace `LineChart` of `lap_mean` for top 3 with pit laps marked; explanation paragraph; "Build your own" editor (compound select + pit-lap inputs per stint, add/remove stint) calling `simulateStrategy`, showing its rank vs optimal, and showing the 422 message inline.
- Visual rules: dark background `#0b0b0d`, cards `#141418` with 1px `#24242a` border, red accent `#E10600` only for primary actions/current selection, numbers in `font-mono tabular-nums`, every chart has axis labels with units, 8-px spacing scale, responsive to 768 px (cards stack).

- [ ] **Step 1:** Implement `api.js`, `theme.js`, components and Strategy Lab.
- [ ] **Step 2:** `cd frontend && CI=true npm run build` → "Compiled successfully".
- [ ] **Step 3:** Run backend + `npm start`; screenshot `/lab?era=2023-2025` for Monza with Playwright (scale 1), look at it; error state check: stop backend, reload → ErrorState with Retry visible.
- [ ] **Step 4:** Commit `feat(ui): v2 app shell and Strategy Lab`.

### Task 12: Tire Model and Race Replay screens

**Files:**
- Create: `frontend/src/v2/components/DegradationChart.jsx`, `v2/pages/TireModel.jsx`, `v2/pages/RaceReplay.jsx`

**Interfaces:**
- Consumes: `getDegradation`, `getRaces`, `getReplay`, `StintBar`, `COMPOUND_COLORS`.
- Tire Model: circuit picker; `DegradationChart` = Recharts `ComposedChart` per selected compound: scatter of `points`, line of `curve.mean`, area `p10–p90`, vertical reference line at `breakpoint` labelled "cliff"; side panel per compound: `b1` (s/lap), `b2` past cliff, breakpoint lap, `n_stints`, sentence `"{n_stints} stints here; estimate {Math.round((1-weight_local)*100)} % pooled toward the {era} {grade||label} average."`.
- Race Replay: race list grouped by season (excluded races greyed with reason); selected race shows a stint chart (one row per top-10 driver, `StintBar` with compound colours, finish position + team) and a highlighted "Model recommendation" row above them; stats: stop-count match ✓/✗, first-stop lap difference, lap-delta MAE for that race.

- [ ] **Step 1:** Implement. **Step 2:** `CI=true npm run build` passes.
- [ ] **Step 3:** Screenshot both screens (Monza 2024 replay) and look at them.
- [ ] **Step 4:** Commit `feat(ui): Tire Model and Race Replay screens`.

### Task 13: Model Report screen

**Files:**
- Create: `frontend/src/v2/pages/ModelReport.jsx`

**Interfaces:**
- Consumes: `getReport`.
- Sections: dataset tiles (races, clean laps, seasons); cleaning funnel (horizontal bar per step with removed count); lap-delta metrics table model vs `baseline_mean`, `baseline_linear`, `lgbm` (MAE/RMSE, best bolded); stop-count confusion matrix (3×3 grid, cell shade by count); pit-window MAE; calibration ("{pct} of actual race times fell inside the simulated 80 % band, n={n}"); fuel effect per era; limitations list verbatim from the API; short methodology paragraph linking to `docs/METHODOLOGY.md` on GitHub.

- [ ] **Step 1:** Implement. **Step 2:** build passes. **Step 3:** Screenshot and look. **Step 4:** Commit `feat(ui): Model Report screen`.

### Task 14: Smoke test, CI job, legacy check

**Files:**
- Create: `frontend/scripts/smoke.mjs`, `.github/workflows/engine.yml`

**Interfaces:**
- `smoke.mjs` (uses globally installed `playwright`): env `BASE_URL` (default `http://localhost:3000`); for each of `/lab`, `/tires`, `/replay`, `/report` (era `2026` and `2023-2025`): wait for network idle, assert page text matches none of `/\bNaN\b|undefined|\bnull\b|Infinity/` and no element with `data-testid="error-state"`; exit 1 with the list of failures. Also loads `/legacy` and asserts the old dashboard header text "STRATEGY DASHBOARD" renders.
- `engine.yml`: on push/PR to any branch touching `backend/strategy_engine/**` or `frontend/**`: job `engine-tests` (ubuntu, Python 3.11, `pip install pandas==2.2.0 numpy==1.26.3 scikit-learn==1.4.0 lightgbm==4.3.0 pyarrow==15.0.0 httpx==0.26.0 fastapi==0.109.0 pytest==8.0.0`, `cd backend && pytest strategy_engine/tests -q`); job `frontend-build` (Node 20, `npm ci`, `CI=true npm run build`).

- [ ] **Step 1:** Write `smoke.mjs`; run it against local servers → exits 0. If it fails, fix the screen, not the test.
- [ ] **Step 2:** Write `engine.yml`; run `venv/bin/pytest strategy_engine/tests -q` locally → all pass.
- [ ] **Step 3:** Commit `test: v2 smoke script and engine CI workflow`.

### Task 15: Documentation

**Files:**
- Create: `docs/METHODOLOGY.md`, `docs/screenshots/{lab,tires,replay,report}.png` (scale 2)
- Modify: `README.md` (rewrite)
- Move: `ENTERPRISE_TECHNICAL_AUDIT_v6.4.md, FRONTEND_V6_COMMAND_CENTER.md, INFRASTRUCTURE_v4.0.md, MOBILE_PWA_v4.0.md, SYSTEM_v5.0_COMPLETE.md, SYSTEM_v6.0_FINAL.md` → `docs/archive/` (`git mv`)

- README sections: one-paragraph pitch; live demo link (Vercel URL, filled in Task 16); screenshots; "How it works" (data → model → simulator → optimizer, 5 bullets); "Results" table with headline numbers copied from `backtest.json` (lap-delta MAE vs baselines, stop-count accuracy, pit-window MAE, calibration); "Limitations"; "Reproduce" (venv, `python -m strategy_engine.pipeline --stage all`, run backend/frontend); "Legacy dashboard" note.
- METHODOLOGY: data sources and coverage, cleaning rules with funnel counts, fuel estimation, model form and pooling formula, simulator assumptions, backtest design and why the lap-delta target avoids leakage, full results, limitations.

- [ ] **Step 1:** Write docs; numbers pasted from current `backtest.json`/`funnel.json` (re-check they match).
- [ ] **Step 2:** Commit `docs: rewrite README around real-data engine; add methodology; archive old docs`.

### Task 16: Deployment verification and handoff

- [ ] **Step 1:** Check Railway: `get-service-config` for project `appealing-truth`, service `f1-strategy-platform` (root `/backend`, branch `main`). Confirm Procfile start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT` and that `strategy_engine/artifacts/` is inside `/backend` so the build includes it; add `pyarrow` is in requirements.
- [ ] **Step 2:** Locally reproduce the production start: `cd backend && PORT=8002 venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8002` → `/api/v2/eras` within 5 s.
- [ ] **Step 3:** Vercel: find the frontend project (`list_projects`), check `REACT_APP_API_URL` points to `https://f1-strategy-platform-production.up.railway.app`; check the branch preview deployment build for this branch succeeded; run `smoke.mjs` with `BASE_URL` = preview URL if its backend is reachable (CORS `ALLOWED_ORIGINS` must include the preview domain — note, don't change production vars without asking).
- [ ] **Step 4:** Push branch. Ask the user to confirm going live: open a PR to `main` (only on their yes), and after merge watch Railway deploy logs (`get-logs`) and Vercel production build; run `smoke.mjs` against the production URL; add the live link to README.
