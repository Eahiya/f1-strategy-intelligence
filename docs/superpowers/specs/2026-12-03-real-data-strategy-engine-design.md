# Real-Data Strategy Engine — Design

Date: 2026-12-03
Status: Draft, awaiting approval

## 1. Intent and why

This project is a **portfolio piece aimed at ML / data-science roles**. A
reviewer (recruiter or technical interviewer) will open a live link, spend a
few minutes, and possibly probe the reasoning.

Today the project undermines itself in front of exactly that audience:

- All "ML" models train on synthetic data produced by hand-written formulas
  (`backend/app/services/data_generator.py`), so reported metrics (e.g. "tire
  model RMSE 0.80") measure how well a model recovers our own formula.
- The optimizer (`backend/app/models/strategy_optimizer.py`) does not use the
  trained models at all; it scores strategies with `deg_rate * tire_age**1.5`,
  ignores circuit `tire_factor`, has no tire cliff, and as a result **3-stop
  wins at every circuit** with identical pit laps (10, 22, 38).
- Generated explanations contradict themselves ("3-stop … 4 tire changes",
  "degradation increased after lap 53" in a 53-lap race, "Monza favors fewer
  stops" while picking the most stops).
- The dashboard shows placeholder values (`AVG 0.00s`, `Q-advantage 0.00`),
  duplicate drivers (NOR as "YOU" and "P2"), events all on "Lap 0", and a 401
  from `/openf1/session` because auth was removed from the frontend only.

The goal is a project where **every number on screen comes from real data or
a model fitted to real data, and the project can show evidence that its
recommendations are sensible.**

## 2. Goals

1. **Real dataset.** Build a clean lap-level dataset of 2023–2026 F1 races
   from OpenF1 (laps, stints, pit, race_control, weather) with Jolpica for
   results/circuit metadata.
2. **Fitted tire/pace model.** A fuel-corrected lap-time model by compound,
   tire age and circuit, with uncertainty, fitted on real stints. Includes a
   learned degradation "cliff" where the data supports it.
3. **Monte Carlo race simulator.** Simulates a strategy many times using the
   fitted model, real pit-loss per circuit (measured from data), and
   historical safety-car / VSC rates per circuit. Produces a distribution of
   race times, not a single number.
4. **Strategy optimizer** that searches pit laps × compound sequences under
   the real rule (at least two dry compounds used) and ranks by expected time
   with risk (e.g. P(beats alternative), p10/p90).
5. **Backtest / evaluation.** Leave-one-race-out (or season holdout)
   evaluation:
   - lap-time prediction error on held-out races vs baselines (naive
     per-compound mean, linear deg);
   - stop-count agreement: does the recommended number of stops match what
     the top-10 finishers actually did;
   - pit-window agreement: distance between recommended pit laps and actual.
   Results are reported honestly, including where the model is wrong.
6. **Honest explanations** generated from the actual numbers (deg rate, pit
   loss, SC probability, time deltas) — no canned text that can contradict
   the result.
7. **Focused dashboard** (4 screens, below) with every value traceable to the
   data/model; no placeholder values.
8. **Reproducible pipeline**: one command builds dataset → fits models →
   runs backtest → writes artifacts; a short notebook / write-up presents the
   methodology and results.

## 3. Non-goals

- Live in-race strategy calls from streaming timing data.
- Reinforcement-learning agent, opponent "AI", digital twin, telemetry
  pipeline: existing modules are not extended. (See §7 for how they are
  treated.)
- Wet-weather strategy modelling (wet races are excluded from fitting and
  flagged; the simulator supports dry races only).
- Driver/team-specific pace modelling beyond a simple car-pace offset.
- Mobile/PWA work, auth, monitoring/infrastructure changes.

## 4. Anti-goals (failure even if it "works")

- Any number on the main screens that is hard-coded, random, or synthetic.
- A model metric reported without a baseline or on training data.
- Explanation text that contradicts the numbers next to it.
- Recommendations that are implausible for well-known races (e.g. 3-stop at
  Monza/Monaco in dry conditions) without the data supporting it.
- A deployed demo that needs network access to F1 data sources at request
  time (it must run from prebuilt artifacts).

## 5. Constraints

- **Data source:** F1's live-timing archive (FastF1's source) now returns
  HTTP 401, so FastF1 cannot load sessions. OpenF1 (`api.openf1.org`,
  2023+) and Jolpica (`api.jolpi.ca`) are reachable and are the sources.
  OpenF1 is rate-limited; ingestion must cache raw responses to disk and be
  resumable.
- **Python 3.11** (pinned deps in `backend/requirements.txt` don't install on
  3.13). Torch is optional and not used by the new engine.
- **Deployment:** frontend on Vercel, backend on Railway (Procfile /
  nixpacks). The backend must load prebuilt artifacts (processed dataset as
  Parquet, fitted model parameters, backtest results) committed to the repo
  or produced in the build — target total artifact size < 20 MB.
- **Startup time:** the backend currently regenerates synthetic data and
  trains models at startup (~1 min). The new engine must start in seconds by
  loading artifacts.
- Keep the existing stack (FastAPI, React 18 + Recharts + Tailwind).

## 6. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Rebuild the core on real OpenF1 data: dataset, fitted model with uncertainty, Monte Carlo sim, backtest; trim dashboard to evidence-driven screens. | Most work and needs network at build time; strongest DS signal. |
| B | Keep synthetic data, fix optimizer/explanations, hand-calibrate, polish UI. | Cheaper, no network; circular-data weakness remains visible to DS reviewers. |
| C | Fix bugs and polish all ~40 existing panels. | Best demo gloss; adds almost nothing to the ML/DS story. |

The user picked **A**.

## 7. Design

### 7.1 Data pipeline (`backend/strategy_engine/data/`)

New package, independent of the old `app/models` code.

- `ingest.py`: for each 2023–2026 race session, pull OpenF1 `laps`,
  `stints`, `pit`, `race_control`, `weather`, `drivers`, plus Jolpica race
  results and circuit info. Raw JSON cached under `data/raw/openf1/…`
  (gitignored). Resumable, rate-limit aware, retries with backoff.
- `build.py`: joins into one lap table: season, round, circuit, driver, team,
  lap number, lap time, compound, tire age (from `tyre_age_at_start` + laps
  into stint), stint number, pit-in/pit-out flags, track status per lap
  (green / SC / VSC / red / yellow, from race_control timing), air/track temp,
  rainfall flag, finishing position.
- Cleaning rules (documented, each with counts of rows removed): drop pit-in,
  pit-out and lap 1; drop SC/VSC/red-flag laps; drop laps > 107% of the
  driver's stint median (traffic/incidents); drop wet races (any rainfall
  flag or intermediate/wet compound) from fitting.
- Derived per-circuit facts from data: measured pit loss (pit-lane time vs
  green lap, median over all stops), SC and VSC occurrence rates per race,
  typical race lap count.
- Output: `artifacts/laps.parquet`, `artifacts/circuits.json`.

### 7.2 Lap-time / degradation model (`strategy_engine/model/`)

- **Fuel correction:** subtract a fuel effect linear in laps remaining
  (coefficient estimated from data, sanity-checked against the commonly cited
  ~0.03 s/lap/kg × ~1.6 kg/lap).
- **Model form (builder may refine):** for each circuit × compound,
  `lap_time = base_circuit + car_offset(team, season) + compound_offset +
  f(tire_age)` where `f` is piecewise: linear degradation up to a
  breakpoint, steeper beyond it (the "cliff"), fitted with a hierarchical /
  partially-pooled approach so circuits with little data on a compound
  borrow strength from the compound's global behaviour.
  Acceptable implementation: statsmodels/scikit-learn with explicit pooling
  (e.g. empirical-Bayes shrinkage of per-circuit parameters toward global);
  a full Bayesian library is not required.
- **Uncertainty:** residual noise per circuit, and parameter uncertainty
  (bootstrap over races) used by the simulator.
- **Comparison model:** a gradient-boosted model (LightGBM, already a
  dependency) on the same features, as a challenger. The backtest decides
  which one the simulator uses; both are reported.
- Output: `artifacts/model.json` (parameters, pooling info, fit metrics).

### 7.3 Monte Carlo simulator and optimizer (`strategy_engine/sim/`)

- Inputs: circuit, (optional) season for car-performance baseline, strategy
  = list of (compound, stint length).
- Each run: sample model parameters (bootstrap draw), per-lap noise, SC/VSC
  events from the circuit's historical rates (SC reduces pit loss and laps
  are slower), sum lap times + pit loss. N = 1,000–5,000 runs, vectorised
  with numpy, target < 1 s per strategy set.
- Optimizer: enumerate 1-, 2- and 3-stop strategies with legal compound
  sequences (≥ 2 different dry compounds), pit laps on a grid then refined
  locally; use common random numbers across strategies so comparisons are
  fair. Rank by mean time; report p10/p50/p90, and P(this beats next best).
- Explanation generator builds text only from computed quantities, e.g.
  "1-stop M→H wins by 6.2 s on average (wins 78 % of simulations). A second
  stop costs 21.4 s of pit loss (measured), but fresh-tire gain over the
  second half is only ~14 s because hard-tire degradation here is low
  (0.04 s/lap)."

### 7.4 Backtest (`strategy_engine/eval/`)

- Leave-one-race-out over all dry 2023–2026 races (model refit excluding the
  target race; cheap enough with the parametric model).
- Metrics, each against baselines:
  - lap-time MAE / RMSE on held-out green laps;
  - stop-count: recommended vs the mode of the top-10 finishers' actual stop
    counts (accuracy, confusion matrix);
  - pit-window: |recommended first-stop lap − actual median first-stop lap|;
  - calibration: fraction of actual (clean) race times inside the simulated
    p10–p90 band for the strategy each driver actually ran.
- Output: `artifacts/backtest.json` + plots for the write-up.

### 7.5 API (FastAPI)

New router `/api/v2/…`, loaded from artifacts at startup:

- `GET /api/v2/circuits` — circuits with data coverage, measured pit loss, SC
  rate, race laps.
- `GET /api/v2/circuits/{id}/degradation` — fitted curves per compound with
  bands, plus the real (fuel-corrected) points they were fitted on (sampled).
- `POST /api/v2/strategy/optimize` — `{circuit, season?, sc_rate_override?,
  pit_loss_override?}` → ranked strategies with distributions, lap-by-lap
  expected trace for the top 3, explanation.
- `POST /api/v2/strategy/simulate` — evaluate one user-defined strategy.
- `GET /api/v2/races/{season}/{round}/replay` — actual strategies run by the
  field in that race vs the model's recommendation.
- `GET /api/v2/model/report` — backtest metrics, baselines, data coverage,
  cleaning counts.

The old endpoints stay in place (no removals) but the new frontend does not
call them. The startup-time synthetic data generation/training is
disabled by default behind an env flag so the backend boots fast.

### 7.6 Frontend — four screens

A new focused app shell replaces the current dashboard as the default route;
the old dashboard remains reachable at `/legacy` (proposal — see §9).

1. **Strategy Lab** (home): pick circuit; shows ranked strategies (cards with
   mean time, gap, win %, p10–p90), a distribution plot (overlaid race-time
   histograms / violins for top 3), a stint bar diagram per strategy, a
   lap-trace chart, and the generated explanation. Sliders to override SC
   rate and pit loss to show sensitivity. "Build your own strategy" editor
   that simulates and ranks it against the optimum.
2. **Tire Model**: per circuit × compound degradation curves with uncertainty
   bands overlaid on the real data points, cliff markers, pooling info
   ("this circuit has 34 medium stints; estimate shrunk 20 % toward global").
3. **Race Replay / Backtest**: pick a past race; stint chart of what the top
   10 actually did vs the model's recommendation; per-race error stats.
4. **Model Report**: dataset coverage, cleaning funnel, metrics vs baselines,
   stop-count confusion matrix, calibration plot, known limitations — the
   page an interviewer reads.

Visual direction: keep the existing dark F1 aesthetic (red accent, mono
numerals) but tighten it — fewer panels, consistent spacing/typography,
official compound colours (soft red, medium yellow, hard white), every chart
labelled with units and data source, loading/empty/error states, responsive
down to tablet width.

### 7.7 Documentation

- README rewritten around the real-data story: problem, data, model,
  evaluation results (with the headline numbers), screenshots, how to
  reproduce, limitations.
- `docs/METHODOLOGY.md` (or notebook) with the plots from the backtest.
- The many version-marketing docs at the repo root (`SYSTEM_v6.0_FINAL.md`,
  `ENTERPRISE_TECHNICAL_AUDIT_v6.4.md`, …) are moved to `docs/archive/`.

### 7.8 Testing

- Unit tests for cleaning rules, fuel correction, compound-rule legality,
  simulator determinism with a fixed seed, explanation/number consistency.
- Golden checks: on fixture data with a known degradation curve, the fit
  recovers parameters; the optimizer prefers fewer stops when pit loss is
  high and deg low, and vice versa.
- API tests for each v2 endpoint against small fixture artifacts.
- Frontend: build passes; a Playwright smoke test loads each screen and
  asserts no placeholder values (`0.00`, `NaN`, `undefined`) appear.

## 8. Decided by the user

- Purpose: portfolio piece for ML / data-science roles.
- Approach A (real data, fitted model, simulator, backtest, focused UI).

## 9. Calls made while writing this (builder-check answers)

- **Plausibility constraints come from data, not hand-tuning.** The
  optimizer may only consider stint lengths within the range actually
  observed for that compound (and compound grade, see below), e.g. ≤ the
  95th-percentile observed stint length, with a pooled fallback. These are
  data-derived and documented, so they are not "hard-coded numbers". If the
  model still recommends something implausible, it is shown as-is and listed
  as a limitation on the Model Report — no manual overrides.
- **Quality bar:** the fitted model must beat the naive baselines on held-out
  lap-time error. Beyond that, the plan is one full pass plus one bounded
  improvement iteration driven by the backtest; then results are reported
  honestly, whatever they are.
- **Compound identity:** races are mapped from SOFT/MEDIUM/HARD labels to
  the physical Pirelli grade (C1–C6) with a small committed table
  (`strategy_engine/data/pirelli_allocations.csv`) built from Pirelli's
  published per-race allocations, with its source cited. Pooling is by
  physical grade within a regulation era; the label is kept for display.
  This is public factual data, not a tuned parameter.
- **Seasons:** ingest 2023–2026 (2026 is the latest completed season, with
  new car and tire regulations). Regulation era (2023–25 vs 2026+) is a model
  factor; tire parameters are **not** pooled across eras. Default
  recommendations use 2026; the era is selectable. Circuits only raced in
  one era show data for that era only.
- **Build order if time is short:** thin end-to-end slice first (dataset →
  parametric model → simulator → optimize endpoint → Strategy Lab screen),
  then backtest + Model Report, then Tire Model and Race Replay screens. Cut
  first, in order: LightGBM challenger, strategy editor, calibration metric,
  docs archiving.
- **Deployment (in scope; user granted Railway access):** backend is
  Railway project `appealing-truth`, service `f1-strategy-platform`,
  auto-deploying `main` from `/backend` (Railpack builder,
  `f1-strategy-platform-production.up.railway.app`, port 8000). Frontend is
  on Vercel. Work happens on the feature branch; before merging, verify the
  backend boots from artifacts on a Railway preview or locally with the same
  start command, and check Vercel's preview build. Going live (merging to
  `main` / promoting) happens only after the user confirms at that moment.
  Set `REACT_APP_API_URL` on Vercel to the Railway domain if it isn't
  already.
- **CI:** new tests run in a new lightweight GitHub Actions job (no Postgres)
  against fixture artifacts. Existing jobs are not changed.

## 10. Left to the builder / proposals to confirm

- Exact model form beyond §7.2 constraints, choice of grid resolution, N
  simulations.
- Whether the old dashboard is kept at `/legacy` or removed (proposal: keep
  at `/legacy`, unlinked from the new navigation).
- Chart library: stay on Recharts unless a distribution plot is impractical
  there.
