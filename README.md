# Pitwall: F1 race strategy from real lap data

**Live app: [f1-strategy-platform.vercel.app](https://f1-strategy-platform.vercel.app)**

Pitwall fits tyre-degradation models to **103,123 real Formula 1 laps (92 races, 2023-2026)**, simulates
thousands of races per candidate strategy, and recommends when to pit and on which tyres. It then checks itself:
every race is held out in turn and the model's recommendation is compared with what the top ten actually did.

The short version of that check: the strategy recommendations match the top ten's number of stops in **58%** of
races and put the first stop **7 laps** (median) from where teams stopped, and **85%** of real race times land
inside the simulated 80% range (slightly too wide; it was 67%). The Bayesian tyre model still does **not** beat a
simple linear wear rate at predicting lap-by-lap times. All of this is measured on held-out races and reported
in the app; see [Results](#results).

![Strategy Lab: recommended plan for the Bahrain Grand Prix](docs/screenshots/lab.png)

## What's in the app

| Screen | What it shows |
|---|---|
| **Strategy Lab** | The fastest plan for a circuit, its expected time and likely range, the other plans ranked, what-if sliders for safety cars and pit loss, and a builder for your own plan. |
| **Tyre Model** | Fitted wear curves per compound with 80% bands and the real laps behind them. |
| **Race Replay** | For each past race: the model's plan (fitted without that race) against the top ten's actual strategies. |
| **Model Report** | Data coverage, the cleaning funnel, every backtest metric, and the known limitations. |

| Tyre Model | Race Replay |
|---|---|
| ![Tyre Model](docs/screenshots/tires.png) | ![Race Replay](docs/screenshots/replay.png) |

## How it works

1. **Data**: lap times, tyre stints, pit stops and race control messages from [OpenF1](https://openf1.org);
   results from [Jolpica](https://github.com/jolpica/jolpica-f1); Pirelli compound allocations from race reports.
2. **Cleaning**: opening laps, pit laps, safety-car and red-flag laps, restarts, wet running and traffic laps are
   removed, leaving 79,411 clean laps. Stops are read from real tyre changes, not the pit-lane table.
3. **Tyre model**: per race, lap time = driver pace + compound offset + wear (with a "cliff") + fuel + warm-up.
   Wear is fitted within stints; a Bayesian hierarchical model (NumPyro) pools races into circuit curves, with
   Pirelli grade effects and a season-to-season spread, so the 80% bands describe the next race at a circuit.
   2023-25 and 2026 cars are separate eras and never pooled.
4. **Simulator**: vectorised Monte Carlo, 2,000 races per plan, with safety cars and VSCs at each circuit's
   measured rate, measured pit losses, tyre parameters drawn from the Bayesian model, persistent (AR(1)) lap
   noise, and common random numbers so plans are compared on identical races.
5. **Optimizer**: enumerates legal 1-3 stop plans, screens them in closed form, simulates the best and refines
   pit laps.

The full method, formulas and cleaning counts are in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Results

Leave-one-race-out backtest over 84 dry races.

| Check | Result |
|---|---|
| Tyre wear: error predicting lap-by-lap slowdown within a stint | 1.030 s, vs 1.018 s for a linear wear rate, 1.069 s for "no wear" and 0.948 s for a LightGBM challenger |
| Stop count matches most of the top ten | 58% of races (48 of 83) |
| Recommended first stop vs top-ten median | 9.4 laps apart on average, 7 laps median |
| Real race times inside the simulated 80% range | 85.2% of 533 drivers (target 75-85%; was 67%) |

This version set out to beat the linear wear rate and bring calibration to about 80%. Calibration went from 67%
to 85.2%, just above the target band. The wear target was **missed**: 1.030 s against 1.018 s, because the model
expects more wear on long stints than happens.

## Limitations

- The tyre model is not more accurate than a linear wear rate on held-out laps: it over-predicts wear more than 20
  laps into a stint. A tyre-management effect (gentler driving on planned long stints) was tested but could not
  be separated from zero, so it is not applied. LightGBM is more accurate, but it has no tyre curve the
  simulator could use.
- The simulated race-time ranges are now slightly too wide (85.2% inside the 80% range) and slightly optimistic.
- The simulator leaves out overtaking, traffic and teams reacting to an actual safety car, so many stop-count
  misses are safety-car races.
- 2026 has one race per circuit so far, so its circuit curves lean on the era average.
- Wet races are excluded.

## Run it locally

```bash
cd backend
python -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/uvicorn strategy_engine.serve:app --port 8000
```

```bash
cd frontend
npm install
REACT_APP_API_URL=http://localhost:8000 npm start
```

The fitted artifacts are committed, so nothing needs downloading to run the app. Rebuilding them needs Python
3.12 and the pinned fitting stack (JAX, NumPyro, LightGBM), which the live API never installs. To rebuild
everything from the public APIs (download, clean, fit, backtest; the backtest takes about an hour on 4 workers):

```bash
cd backend && python3.12 -m venv venv && venv/bin/pip install -r requirements-fit.txt
```

```bash
cd backend && venv/bin/python -m strategy_engine.pipeline --stage all --workers 4
```

Tests: `cd backend && venv/bin/pytest strategy_engine/tests` (engine; needs `requirements-fit.txt`) and
`BASE_URL=http://localhost:3000 node frontend/scripts/smoke.mjs` (every screen in both eras).

## Deployment

The API runs on Vercel's Python runtime from `backend/` (`pyproject.toml` names `strategy_engine.serve:app` and
installs only the five packages it needs); the React app is a separate Vercel project pointed at it with
`REACT_APP_API_URL`.

Design notes from earlier versions of this project are in [docs/archive](docs/archive).

Unofficial project, not associated with Formula 1.
