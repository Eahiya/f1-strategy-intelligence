# Pitwall

**Formula 1 race strategy, simulated from real lap data.**

[![Live app](https://img.shields.io/badge/live-f1--strategy--platform.vercel.app-e10600)](https://f1-strategy-platform.vercel.app)
[![CI](https://github.com/Eahiya/f1-strategy-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/Eahiya/f1-strategy-intelligence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab)
![React 18](https://img.shields.io/badge/react-18-61dafb)

Pitwall fits tyre models to **103,123 real Formula 1 laps** from **92 races (2023–2026)**. It then simulates
**2,000 races** for every legal pit plan and recommends when to stop and on which tyres. You can watch any of
those races play out on the real circuit, change the conditions, and see how the model's plans compare with
what teams actually did in races it never saw.

**[Open the live app →](https://f1-strategy-platform.vercel.app)**

![One simulated race at Miami, played on the real circuit outline](docs/screenshots/race.gif)

<sub>One simulated Miami Grand Prix. Each dot is a pit plan; the running order and gaps update lap by lap.</sub>

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [How accurate is it?](#how-accurate-is-it)
- [Limitations](#limitations)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [API](#api)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Deployment](#deployment)
- [Data sources and acknowledgements](#data-sources-and-acknowledgements)
- [Contributing](#contributing)
- [Code of Conduct](#code-of-conduct)
- [License](#license)

## Features

**Strategy Lab**
- Four tabs: **Plan** (the recommendation, with the what-if sliders beside it), **Watch** (one simulated race),
  **Compare** (head-to-head and your own plan) and **Race craft** (undercuts and racing the field). Each section
  opens with one line; the details sit behind "How this works".
- Shows the fastest plan for any circuit, with its expected race time, likely range and win rate against the
  next-best plan.
- Ranks every other plan by how much time it loses.
- **Watch one simulated race.** One of the 2,000 races plays on the real circuit outline, with a dot for each of
  the top plans. The track turns yellow under a safety car. Every pit stop is explained: whether it moved from
  the plan, and why. Both race views play at the real pace of the race by default, with a race clock; speed up
  to 2-5x, or play the whole race in 40 s.
- **Plans that react.** A plan stops sooner when its tyres wear faster than expected, stays out when they last,
  and comes in early for a safety car, as a team would.
- **What if.** Change the safety-car rate or the pit-stop time loss, and every plan is simulated again.
- **Try your own plan.** Build a strategy stint by stint and run it through the same simulated races as the
  recommendation, so the comparison is like-for-like.
- **Head-to-head.** Pick any two plans, or your own against one, and see how often each finishes ahead on the same
  2,000 races, the typical margin, the race-by-race spread, and how a safety car changes it.
- **Undercut or overcut?** You're behind a car: set the gap, both cars' tyres and how much quicker you are (or
  pick two teams from Team Pace). The two cars race 2,000 times: how often you're ahead after both stops and at
  the flag, if they cover 1, 2 or 3 laps later, and the same if they pit first and you stay out. Each circuit shows
  how much quicker a car needs to be to pass there: 1.5 s/lap at Monaco, under 0.1 s/lap at Abu Dhabi.
  A correction measured on 157 real undercuts is built in: the car behind loses 1.9 s around the stops (the car
  ahead pushes on its in-lap) and gains 1.2 s for each lap the car ahead waits (it had been held up, its pace
  hidden until it is in clean air). Each real undercut predicted with the tyre model and that correction refitted
  without its race, and both cars at their pre-race pace forecast: the simulation called 60% right (63% where
  both cars' pace was known), against 54% for "the car ahead keeps the place" and 47% for "the car that pits
  first wins".
- **Race the field.** Put a plan on a full grid from any slot, as any driver: the other cars run the plans their
  drivers used here last time at this season's race pace, and anyone stuck behind a slower car has to pass it at
  the circuit's measured rate. Shows the finishing place and the time lost in traffic. **Rank the top plans from
  this slot** races the five quickest plans on an empty track against the same field and orders them by
  finishing place: from pole at Monaco a 1-stop (5th quickest on an empty track) comes out best; from 10th at the
  Hungaroring a 1-stop beats the quicker 2-stop.
- **Share a scenario.** The address keeps every setting: what-if values, your plan, the head-to-head pair and the
  simulated race on screen, and the tab you are on (`?tab=plan|watch|compare|craft`). **Copy link** copies it, and
  the link opens on exactly that view.

**Tyre Model**
- Shows fitted wear curves for each compound at each circuit, with 80% bands and the clean laps behind them.
- Draws a tyre that never ran at a circuit dashed, because that curve is borrowed from the season average, not
  measured.

**Race Replay**
- **Watch the real race.** Every car is played back on the circuit from its real lap times, in team colours,
  with a live running order, gaps, tyres, pit stops and safety-car periods. Scrub to any lap; at the flag it notes
  any car classified lower after a penalty or disqualification. Time stopped under a red flag is cut.
  Miami 2025 can't be replayed: the timing feed lost laps 2 to 25.
- For each past race, the model is refitted with that race left out and asked for a plan. Its plan is shown
  against the top ten's actual strategies, with safety-car laps marked.

**Team Pace**
- **Who has the pace?** Each team's race pace per season, as its average gap to the fastest car with an 80%
  range, and round by round: a line for the car's underlying pace (upgrades show as it moves) and a dot for each
  race (some cars suit some tracks).
- Teammates compared in the same car, with how often each finished a race ahead on pace.
- Checked by predicting each race from the races before it: off by 0.34 s/lap per driver in 2023–25, against
  0.47 for "same as last race" and 0.37 for the season average. In 2026 it only matches the season average.
- Tested whether some teams wear their tyres faster: on held-out races, no clear difference, so the Strategy Lab
  plans for an average car.

**Model Report**
- Shows data coverage, the cleaning funnel, every backtest metric, calibration by decile and the known
  limitations, as measured on held-out races.

The app works on phones, and has separate models for **2023–25 cars** and the new **2026 cars**.

## Screenshots

| Strategy Lab | One simulated race |
|---|---|
| ![Strategy Lab: the recommended plan for the Miami Grand Prix](docs/screenshots/lab.png) | ![A simulated Miami race paused under the safety car on the Watch tab, with each plan's pit stops explained](docs/screenshots/race.png) |

| Tyre Model | Race Replay |
|---|---|
| ![Tyre Model: wear curves at Qatar 2026, with the unmeasured soft drawn dashed](docs/screenshots/tires.png) | ![Race Replay: the model's plan for the 2023 Saudi Arabian Grand Prix against the top ten](docs/screenshots/replay.png) |

| Team Pace | Model Report |
|---|---|
| ![Team Pace: the 2025 ranking with 80% ranges, round-by-round pace and teammates](docs/screenshots/pace.png) | ![Model Report: backtest metrics and calibration](docs/screenshots/report.png) |

| On a phone |
|---|
| <img src="docs/screenshots/phone-lab.png" width="48%" alt="Strategy Lab on a phone"> <img src="docs/screenshots/phone-race.png" width="48%" alt="A simulated race on a phone"> |

## How it works

```mermaid
flowchart LR
    A[OpenF1 laps, stints,<br/>pit stops, race control] --> C[Clean laps<br/>79,411 of 103,123]
    B[Jolpica results<br/>Pirelli allocations] --> C
    C --> D[Bayesian hierarchical<br/>tyre model]
    D --> E[Monte Carlo simulator<br/>2,000 races per plan]
    E --> F[Optimizer<br/>1–3 stop plans]
    F --> G[FastAPI /api/v2]
    G --> H[React app]
    D -. leave one race out .-> I[Backtest]
    E -.-> I
```

1. **Data.** Lap times, tyre stints, pit stops and race control messages come from [OpenF1](https://openf1.org).
   Results come from [Jolpica](https://github.com/jolpica/jolpica-f1), and Pirelli compound allocations from
   race reports.
2. **Cleaning.** Opening laps, pit laps, safety-car and red-flag laps, restarts, wet running and laps in traffic
   are removed, leaving 79,411 clean laps. Stops are read from real tyre changes, not the pit-lane table.
3. **Tyre model.** For each race, lap time = driver pace + compound offset + wear + fuel + warm-up. Each tyre
   has a "cliff", a lap after which it wears faster. Each cliff is also checked on races held out of the fit:
   none predicts wear clearly better than steady wear, but the cliffs are kept because the race calls are much
   better with them (see below). A Bayesian hierarchical model (NumPyro) pools races into circuit curves, with Pirelli grade effects
   and a season-to-season spread, so its 80% bands describe the *next* race at a circuit. 2023–25 and 2026 cars
   are separate eras and are never pooled.
4. **Simulator.** A vectorised Monte Carlo runs 2,000 races per plan. It includes:
   - safety cars and VSCs at each circuit's measured rate;
   - measured pit losses: cheaper under a safety car or VSC, and cheapest once the field is already behind the
     safety car;
   - tyre parameters drawn from the Bayesian model;
   - the cost of the starting tyre on lap 1, measured against medium starters from the same grid slots (cold
     hards lose 1.1 s off the line in 2026, 0.15 s in 2023-25);
   - persistent lap noise;
   - plans that react to tyre wear and safety cars within each race.

   Every plan runs through the same random races, so the differences between plans are not sampling noise.
5. **Optimizer.** Enumerates legal 1–3 stop plans, screens them in closed form, simulates the best and refines
   their pit laps.
6. **Team pace.** Each driver's fuel- and tyre-corrected pace in each race, from the race's tyre fit, is split
   into the team's trend (a random walk across rounds), a one-race term for how well the car suits the track,
   the driver's offset within the team and the field's shift. The model is linear and Gaussian, so its
   posterior is exact; its four spreads are chosen by marginal likelihood.
7. **Passing and the undercut.** The running order on every lap is rebuilt from cumulative lap times. Each green
   lap a car starts within a second of the car ahead is a chance to pass (about 14,000 in dry races); the chance
   is logistic in the follower's expected pace advantage (driver, compound and tyre age, from the race's own fit)
   and the gap, with circuit intercepts pooled towards the era's average. The undercut tool runs two cars on the
   circuit's tyre model, pit loss and lap noise; a car that can't pass sits 0.7 s behind, the median gap of
   close laps without a pass, and the measured undercut correction is added. Safety cars are left out. "Race the
   field" applies the same passing rule to a full grid lap by lap: real plans from the last dry race here, season
   race pace, a held-up car 0.7 s behind, and the queue closing up to 1 s behind a safety car.
8. **Circuit maps.** Each outline is traced from one clean racing lap of real car positions (OpenF1
   `/location`) and resampled to 300 points. All 26 circuits have a map.

The full method, formulas and cleaning counts are in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## How accurate is it?

Every number below is measured by a **leave-one-race-out backtest** over 84 dry races: each race is held out in
turn, the whole model is refitted without it, and its predictions are compared with what happened.

| Check | Result |
|---|---|
| Real race times inside the simulated 80% range | **81.8%** of 533 drivers (target 75–85%) |
| Recommended stop count matches most of the top ten | **59%** of races (49 of 83) |
| Recommended first stop vs the top ten's median | 8.5 laps median, 10.9 laps mean |
| Tyre wear: error predicting lap-by-lap slowdown within a stint | **0.993 s**, against 1.018 s for a linear wear rate, 1.069 s for "no wear" and 0.948 s for a LightGBM challenger |
| Real undercuts called right (held out) | **60%** of 157, against 54% for "the car ahead keeps the place" |

The race-time ranges are well calibrated, and the tyre model now beats a simple linear wear rate on per-lap
error. That came from measuring tyre management: the longer a stint is planned, the more slowly its tyres wear
(14% less per extra 10 laps in 2023-25, 33% in 2026). It lifted the stop-count match from 47 to 49 races, but
pushed the recommended first stops about a lap later. Charging the starting tyre on lap 1 brought them back
(10.9 laps from the real ones on average, from 11.5; median 8.5): fewer plans now start on hards.

## Limitations

- **Tyre wear on long stints.** The model still expects more wear than happens beyond about 20 laps into a stint
  (30-45 laps in: 1.05 s against 0.83 s), though half the earlier gap. LightGBM is more accurate per lap, but it
  has no tyre curve the simulator could use.
- **Single races vary a lot.** One simulated race can swing by tens of seconds between plans. This is mostly
  because each compound's pace is uncertain by about 0.85 s a lap. The averages over 2,000 races are stable.
- **Traffic is a separate tool.** The plan ranking runs on an empty track; "Race the field" and the undercut
  tool add track position, and the Lab can rank its five quickest plans by finishing place from a grid slot.
  Race the field leaves out first-lap place changes. Many stop-count misses are races where a safety car fell at a convenient moment.
- **Passing differs less between circuits than you might expect.** Most of the difference comes from pace and
  the gap; held-out races gain little from a separate rate per circuit, so thinly raced circuits sit close to
  the average. In the undercut check, 48 of the 157 attempts have no pre-race pace for one of the cars (early
  rounds), so those run at equal pace.
- **2026** has one race per circuit so far, so its circuit curves lean on the era average.
- **Wet races** are excluded.

## Tech stack

| Layer | Tools |
|---|---|
| Modelling | Python 3.12, NumPy, pandas, JAX + NumPyro (Bayesian hierarchy), LightGBM (challenger model) |
| API | FastAPI, Pydantic |
| Frontend | React 18, Vite, React Router, Tailwind CSS, Recharts, SVG circuit maps |
| Testing | pytest, Vitest, ESLint, Playwright smoke test |
| Hosting | Vercel (Python runtime for the API, static build for the app), GitHub Actions CI |

## Getting started

### Prerequisites

- Python 3.12
- Node.js 20+

### Run the API

The fitted models are committed in `backend/strategy_engine/artifacts/`, so nothing needs downloading.

```bash
cd backend
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/uvicorn strategy_engine.serve:app --port 8000
```

### Run the app

```bash
cd frontend
npm install
REACT_APP_API_URL=http://localhost:8000 npm start
```

Then open http://localhost:3000. `npm run build` writes the production build to `frontend/build/`.

### Rebuild the models from scratch (optional)

Rebuilding needs the pinned fitting stack (JAX, NumPyro, LightGBM), which the live API never installs. The
pipeline downloads everything from the public APIs, cleans it, fits the models, traces the circuit maps and runs
the backtest. The backtest takes about an hour on 4 workers.

```bash
cd backend
python3.12 -m venv venv
venv/bin/pip install -r requirements-fit.txt
```

```bash
cd backend
venv/bin/python -m strategy_engine.pipeline --stage all --workers 4
```

Single stages are `--stage fit`, `--stage pace`, `--stage passing`, `--stage backtest` and `--stage tracks`.

## API

Base path: `/api/v2`. All responses are JSON.

| Method | Endpoint | Returns |
|---|---|---|
| GET | `/eras` | The available eras (`2023-2025`, `2026`) and the default |
| GET | `/circuits?era=` | Circuits with race counts, pit losses, safety-car rates and tyre allocations |
| GET | `/circuits/{circuit}/degradation?era=` | Fitted wear curves, bands and the clean laps behind them |
| GET | `/circuits/{circuit}/track` | The circuit outline as SVG points |
| POST | `/strategy/optimize` | Every plan ranked, with race-time distributions, average lap times and a plain-language explanation |
| POST | `/strategy/simulate` | Results for one plan you define |
| POST | `/strategy/compare` | Two plans on the same races: share won, margin percentiles and histogram, with and without a safety car |
| POST | `/strategy/sample-race` | One simulated race lap by lap: lap times, safety cars, and each pit stop with the reason it moved |
| GET | `/races?era=` | Past races available for replay |
| GET | `/races/{season}/{round}/replay` | The held-out plan against the top ten's actual strategies |
| GET | `/races/{season}/{round}/trace` | Every car's real lap times, pit stops and tyres, for the track-map replay |
| POST | `/strategy/undercut` | Two cars, one place: the undercut and overcut with 1-3 laps between stops, after the stops and at the flag |
| POST | `/strategy/field` | Your plan on a full grid from a chosen slot: finishing place and time lost in traffic |
| POST | `/strategy/field/rank` | The five quickest plans raced against the same field from a slot, best finishing place first |
| GET | `/pace?era=&season=` | Team ranking, round-by-round pace, teammate gaps and the held-out checks for one season |
| GET | `/model/report` | Dataset, cleaning funnel, backtest metrics and limitations |

The POST endpoints take `era` and `circuit`, plus optional `sc_per_race` and `pit_loss_s` to override the
measured conditions. For example:

```bash
curl -X POST https://f1-strategy-engine-api.vercel.app/api/v2/strategy/optimize \
  -H 'content-type: application/json' \
  -d '{"era": "2023-2025", "circuit": "miami", "sc_per_race": 3}'
```

## Project structure

```
backend/strategy_engine/
├── data/        # OpenF1 and Jolpica clients, ingest, lap cleaning, Pirelli allocations, circuit outlines
├── model/       # Bayesian hierarchy, degradation, fuel, tyre management, lap noise, team pace, passing, baselines
├── sim/         # Monte Carlo simulator, optimizer, undercut and full-field traffic races, explanations
├── eval/        # Leave-one-race-out backtest
├── artifacts/   # Fitted models, backtest results, lap table and circuit outlines (committed)
├── tests/       # pytest suite
├── pipeline.py  # Rebuilds every artifact from the public APIs
├── runtime.py   # Engine the API calls into
└── api.py       # FastAPI routes (/api/v2)
frontend/src/v2/
├── pages/       # Strategy Lab, Tyre Model, Race Replay, Team Pace, Model Report
├── components/  # Charts, stint bars, the simulated race and track map
└── *.js         # API client and pure helpers, with Vitest tests
docs/
├── METHODOLOGY.md   # Full method and results
└── screenshots/
```

[docs/archive](docs/archive) holds design notes from earlier versions of the project.

## Testing

```bash
cd backend && venv/bin/pytest strategy_engine/tests -m "not slow"   # fast engine tests, about a minute
cd backend && venv/bin/pytest strategy_engine/tests                # everything, including fits and backtests
```

```bash
cd frontend && npm test && npm run lint
```

```bash
cd frontend && BASE_URL=http://localhost:3000 node scripts/smoke.mjs   # every screen, both eras, in a real browser
```

GitHub Actions runs on every push and pull request, all jobs in parallel: the fast engine tests (under a minute),
the model fits and backtests split across five machines (about 7 minutes), the frontend lint, tests and build, and
the browser smoke test against a local API.

## Deployment

- **API:** runs on Vercel's Python runtime from `backend/`. `pyproject.toml` names `strategy_engine.serve:app`
  and installs only the five packages it needs.
- **App:** the Vite build of the React app is a separate Vercel project, pointed at the API with `REACT_APP_API_URL`.
- **Elsewhere:** `backend/Procfile` and `requirements.txt` run the same API with uvicorn on hosts such as Railway.
- **Releases:** both deploy from `main`.

## Data sources and acknowledgements

- [OpenF1](https://openf1.org): lap timing, tyre stints, pit stops, race control messages and car positions.
- [Jolpica F1](https://github.com/jolpica/jolpica-f1), the successor to the Ergast API: calendars and results.
- Pirelli compound allocations from public race reports.

The MIT licence covers this project's code. The race data belongs to its respective sources and is used under
their terms.

## Contributing

Bug reports, questions about a result and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers
setting up, the checks to run before a pull request, and what model changes need to show.

## Code of Conduct

Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md), adapted from the
Contributor Covenant.

## License

Released under the [MIT License](LICENSE). Copyright © 2026 Eahiya Azad.

---

<sub>Pitwall is an unofficial project. It is not associated in any way with the Formula 1 companies. F1, FORMULA ONE,
FORMULA 1, FIA FORMULA ONE WORLD CHAMPIONSHIP, GRAND PRIX and related marks are trade marks of Formula One
Licensing B.V.</sub>
