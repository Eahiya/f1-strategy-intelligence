# Methodology

How Pitwall turns public timing data into tyre models, race simulations and strategy recommendations, and how
well that holds up on races it has not seen. Every number on this page comes from the committed artifacts in
`backend/strategy_engine/artifacts/` (`funnel.json`, `model.json`, `backtest.json`), which
`python -m strategy_engine.pipeline --stage all` rebuilds from scratch.

## 1. Data

| Source | What it gives | Used for |
|---|---|---|
| [OpenF1](https://openf1.org) | every lap time, tyre stints, pit lane visits, race control messages, weather | the lap table |
| [Jolpica](https://github.com/jolpica/jolpica-f1) (Ergast successor) | calendar, results, classified positions | race list, top-ten finishers |
| Wikipedia race reports | Pirelli's compound allocation per race (e.g. C3/C4/C5) | mapping Soft/Medium/Hard to the actual rubber |

Coverage: **92 races, 2023 to 2026, 26 circuits, 103,123 laps.** The 2026 cars run under new technical
regulations, so 2023-2025 and 2026 are separate **eras**: tyre parameters are never pooled across them.

## 2. Cleaning: from raw laps to clean laps

A lap is only used for fitting tyre wear if it is a representative green-flag racing lap. Each rule removes laps
in this order (a lap is counted against the first rule it breaks):

| Rule | Laps removed |
|---|---:|
| Opening lap (standing start) | 1,876 |
| Pit entry lap (a tyre change at the end of the lap, or a pit lane visit) | 3,659 |
| Pit exit lap | 3,373 |
| No lap time recorded | 257 |
| Safety car, virtual safety car or red flag on that lap | 4,725 |
| First green lap after a neutralisation (cold tyres, bunched field) | 1,869 |
| On intermediate or wet tyres | 3,581 |
| Rest of a wet race (≥ 10% of the race's laps on wet-weather tyres) | 3,861 |
| Traffic or incidents (over 107% of the driver's stint median) | 511 |
| **Clean laps used for fitting** | **79,411** |

Rules that needed care, found by looking at the data rather than assumed:

- **Stops come from real tyre changes**, not from the pit-lane table. OpenF1's pit table was a lap late on 12%
  of records and logs safety-car drive-throughs; stint records split by mistake (same compound, tyre age
  continuing) are merged back together.
- **Neutralisation windows** are read from race control text. A virtual safety car that is upgraded to a full
  safety car is closed at the upgrade; a window with no end message closes at the next red flag. 2026 race
  control uses shorter wording ("VSC DEPLOYED"), which is accepted.
- **Rain alone does not make a race wet.** The rain sensor fired in 21 races, 9 of which had no laps on wet
  tyres at all; treating those as wet threw away 15,875 good laps.

## 3. The tyre model

For each race, a lap time is modelled as

```
lap_time = driver_pace + compound_offset + b1 * age + b2 * max(0, age - breakpoint)
           + fuel * laps_remaining + warmup * [first flying lap of a stint] + noise
```

- `age` is laps on that set of tyres; `b1` is wear per lap before the "cliff", `b2` the extra wear per lap
  after it, `breakpoint` where the cliff starts.
- **Wear slopes are fitted within stints** (a fixed effect per driver and stint), so that a driver pitting onto
  a faster car state cannot leak into the slope. Compound offsets come from a second pass on the wear-corrected
  times with a fixed effect per driver.
- **Fuel** is one number per era: 0.056 s per lap of fuel (2023-25 cars) and 0.049 s (2026 cars), identified
  from drivers who stopped on different laps.
- **Warm-up**: the first flying lap on new tyres is 0.15 s (2023-25) and 0.29 s (2026) slower, measured as a
  step in the data and charged once per stint in the simulator.
- **Breakpoints** are fitted per era and Pirelli grade.

### Pooling across races and circuits: a Bayesian hierarchical model

A single race gives a noisy estimate, so every race's estimate of each parameter (compound offset, `b1`, `b2`)
is pooled in a hierarchical model, fitted separately per era and parameter with NumPyro (NUTS, 2 chains):

```
y_race      ~ Normal(theta_race, se_race)                 the race's own estimate and its standard error
theta_race  ~ Normal(mu_cell, sigma_season)               season-to-season change at that circuit
mu_cell     = mu_compound + g_grade + tau_circuit * u     the circuit's long-run value
g_grade     ~ Normal(0, tau_grade)                        Pirelli grade effect (C1-C6)
```

- Grades are **crossed** with Soft/Medium/Hard labels (C3 is the hard at one race and the soft at another), so
  the grade enters as an additive effect, not a level nested under the label.
- `sigma_season` is what the earlier empirical-Bayes shrinkage left out: how much a circuit really changes from
  one year to the next. Without it a circuit raced three times looked more certain than it is.
- 2026 has one race per circuit so far, and one race per circuit cannot separate season spread from circuit
  spread. When fewer than 10 circuit/compound pairs have repeated races, `sigma_season` takes its prior from the
  2023-25 fit (mean and spread of its posterior).
- A fit is accepted only with r-hat at most 1.05 and at most 1% divergent transitions; otherwise it is re-run
  longer, then from a fresh seed, and the pipeline stops if all three attempts fail. The shipped fits have
  r-hat between 1.009 and 1.047 and at most 1.0% divergences (`model.json`, `hierarchy`).
- A race only contributes a compound with at least 3 stints and 20 clean laps on it; a grade seen in fewer than
  40 stints in an era (C6) falls back to its Soft/Medium/Hard label.
- The 80% bands on the Tyre Model screen are **predictive**: posterior draws of `mu_cell` plus a fresh season
  change, so they answer "what will this circuit look like next race", not "what was its average". The simulator
  draws its tyre parameters from the same draws.
- The live API only reads the saved draws; JAX and NumPyro are used offline for fitting and never deployed.

### Tyre management

Drivers who plan a long stint drive it more gently, and teams only run long stints on tyres that are lasting.
Either way, the longer a stint is planned, the more slowly its tyres wear from the first lap: the early wear
rate falls from about 0.12 s/lap in stints of up to 15 laps to 0.03 s/lap in stints of 30 laps or more. The
model scales each stint's wear by

```
wear_multiplier(L) = clip(exp(-m * (L - 20) / 10), 0.5, 1.5)      L = the stint's planned length
```

`m` is chosen per era on a grid (0 to 1 in steps of 0.05) by the mean absolute error of within-stint lap-time
change against the era's own fitted curves, the same quantity the backtest scores; absolute error, because laps
behind traffic would decide a squared fit. It is refitted in every backtest fold without the held-out race. The
build gives `m = 0.15` for 2023-25 (each extra 10 planned laps cuts wear by 14%) and `m = 0.40` for 2026 (33%).
Earlier versions fitted per-stint slopes by least squares and set `m = 0` unless a bootstrap interval excluded
0; it never did, and the model over-predicted long-stint wear by a factor of two. Most races barely constrain
`m` (their stints are near 20 laps), so the held-out backtest below is the test that decides it.

## 4. Race simulator

A vectorised Monte Carlo simulator runs each candidate strategy over 2,000 simulated races:

- lap time = base pace + tyre model + fuel + warm-up + lap-to-lap noise;
- lap 1 adds the cost of the starting tyre. Opening laps are dropped from the tyre fits, so the tyre model cannot
  see what a standing start on cold tyres costs. Per era, the lap-1 times of dry races are regressed on the race
  (one intercept each), the grid slot and the starting compound, against medium starters; pit-lane starts and
  lap-1 times more than 15 s from the race median are left out (`model/start.py`). Hards cost 1.12 s (± 0.46,
  36 starters) in 2026 and 0.15 s (± 0.28, 134) in 2023-25; softs -0.14 s and +0.14 s, within noise. Each slot
  further back costs about 0.6 s. It is refitted in every backtest fold without the held-out race;
- the noise has the circuit's residual spread and is **persistent**: a slow lap tends to be followed by another
  (AR(1), phi = 0.62 for 2023-25 and 0.60 for 2026). Independent noise averages out over 50+ laps and made
  simulated race times far too certain; phi is estimated from the lag 1-5 autocorrelations of clean-lap
  residuals within stints, corrected for the bias that de-meaning each stint introduces;
- safety cars and virtual safety cars arrive at each circuit's measured rate (Poisson) for its measured length,
  at random laps; neutralised laps are 1.44x (SC) and 1.17x (VSC) slower;
- a pit stop costs the circuit's measured green-flag pit loss, or 0.90x that under a safety car (the ratio of
  measured safety-car to green pit losses, pooled over all races);
- every strategy sees the **same** random races (common random numbers), so differences between plans are not
  noise between draws;
- plans **react within the race**: each stint's planned length is a target, not a fixed lap. A stint ends
  sooner when that race's tyres wear faster than the plan assumed and later when they last (by up to 30%,
  within each tyre's observed life), and a stop due within the last 30% of a stint is brought forward to a
  safety car or VSC. The backtest still scores real drivers' strategies exactly as they ran.

The optimizer enumerates legal 1 to 3 stop plans (at least two dry compounds, stints within each tyre's observed
life), pre-screens them with closed-form stint costs, simulates the best candidates and refines pit laps by ±1-2
laps. Plans less than 0.5 s apart on average are reported as a tie.

What the simulator does **not** model: overtaking and track position, traffic, and gap compression behind the
safety car (why paddock rules of thumb put the safety-car pit discount nearer 50% than the 10% measured here for
a single car). "Racing the field" below adds all three.

### Racing the field (traffic)

The plans above run on an empty track. "Race the field" (`sim/field.py`) puts one plan on a full grid. Every car
gets free-air lap times from the same simulator: its own plan (reacting to its tyres and safety cars), its own
pace and its own lap noise, with the track's tyre draw and safety cars shared. The other cars run the plans their
drivers ran in the latest dry race at the circuit (the quickest car gets the winner's plan) at the season's driver
race pace from Team Pace. The grid is in pace order with your car in the slot you choose, 0.25 s apart.

The laps are then run in order. A car that would cross the line closer than 0.7 s behind the car ahead on the road
tries to pass, with the circuit's passing odds for its expected pace advantage (without lap noise, as the odds were
fitted) and the gap; if it fails, it finishes 0.7 s behind. Nobody passes under a safety car or VSC, and a car on
its in-lap is in the pit lane, so it neither holds anyone up nor is held up. Behind a safety car the queue closes
up: a car more than 1 s behind the car ahead on the road is brought up to 1 s (a VSC keeps the gaps). Over 300
races this gives the finishing place and the time lost to traffic. Not modelled: first-lap place changes.

**Ranking plans in traffic.** The Lab's five quickest plans on an empty track are each raced against the same
field (same seats, same simulated races) from the chosen slot and ordered by mean finishing place, then race time.
Track position changes the answer often: from pole at Monte Carlo a 1-stop, 5th quickest on an empty track,
finishes best (P2.1 on average against P4.6 for the quickest 3-stop); from 10th at the Hungaroring the 1-stop
(P7.0) beats the quicker 2-stop (P10.2). As a check, a car of median pace on the same plan as everyone starting last gains about 3
places at Monte Carlo and about 7 at Monza.

## 5. Backtest design

Every race is held out in turn (leave-one-race-out). The model is refitted without it, and then:

1. **Tyre wear**: predict how much each lap within a stint slows down relative to the stint's first clean lap.
   Using the change *within a stint* as the target means the held-out driver's pace and the circuit's base lap
   time, which the model never saw, cancel out; only the tyre curve is tested.
2. **Stop count**: does the recommended number of stops match what most of the top ten did?
3. **Pit timing**: distance between the recommended first stop and the top ten's median first stop.
4. **Calibration**: for each top-ten driver with a complete lap record, simulate the strategy they actually ran
   with their own pace; how often does their real race time fall inside the simulated 10th to 90th percentile?

The tyre model is compared with three alternatives: predict no change, a single linear wear rate per compound
and era, and a LightGBM model on the same features (a flexible challenger with no explicit tyre curve).

A circuit raced only once in an era (every 2026 circuit) has no data left when its race is held out. Its
tyre curve then comes from the era and grade averages, and its lap-noise level from the era's pooled level in
the held-out model, so the width of its simulated range owes nothing to the race being scored.

Two quantities are not fully held out: the fuel effect and the cliff breakpoints are fitted once per era on all
races, and circuit facts (pit loss, safety-car rate) include the held-out race. Both make the results mildly
optimistic.

## 6. Results

Leave-one-race-out over the 84 dry races (`backtest.json`). The Bayesian pooling, tyre-management estimate and
noise persistence are all refitted inside every fold, without the held-out race.

**Tyre wear: error predicting lap-by-lap slowdown within a stint (75,122 held-out laps; lower is better)**

| Model | Mean absolute error | RMSE |
|---|---:|---:|
| No wear (predict no change) | 1.069 s | 1.439 s |
| Single linear wear rate per compound | **1.018 s** | 1.402 s |
| Pitwall Bayesian tyre model (used for strategy) | **0.993 s** | 1.383 s |
| LightGBM challenger (no tyre curve; not used for strategy) | 0.948 s | 1.383 s |

The tyre model now beats the linear wear rate: 0.993 s against 1.018 s (it was 1.027 s before the
tyre-management fit). It is level up to 10 laps into a stint and better beyond. It still expects more wear on long
stints than happens, but half as much as before:

| Laps into the stint | Held-out laps | Measured slowdown | Model predicts | Model error | Linear error |
|---|---:|---:|---:|---:|---:|
| 0-5 | 18,848 | -0.10 s | 0.00 s | 0.762 s | 0.758 s |
| 5-10 | 16,592 | 0.22 s | 0.22 s | 0.910 s | 0.913 s |
| 10-15 | 13,804 | 0.47 s | 0.42 s | 0.967 s | 0.992 s |
| 15-20 | 10,330 | 0.60 s | 0.62 s | 1.028 s | 1.083 s |
| 20-30 | 10,676 | 0.64 s | 0.81 s | 1.210 s | 1.255 s |
| 30-45 | 4,070 | 0.83 s | 1.05 s | 1.440 s | 1.538 s |
| 45+ | 802 | -0.06 s | 1.61 s | 2.911 s | 3.147 s |

**Strategy and calibration**

| Check | Result |
|---|---|
| Stop count matches what most of the top ten did | **59%** of races (49 of 83 with a recorded top ten) |
| Recommended first stop vs top-ten median first stop | 10.9 laps apart on average, 8.5 laps median |
| Real race times inside the simulated 80% range | **81.8%** of 533 drivers (target band 75-85%, ideal 80%) |

The tyre-management fit improved the stop count (from 47 of 83) but moved the first stop about a lap later
(11.5 laps mean, 9.5 median). The cause: a third of the plans started on hards, which cost nothing on lap 1 in
the model, while most teams start on mediums. With the lap-1 cost of the starting tyre, plans starting on hards
fell from 38 to 32 and the first stop came back to 10.9 laps mean, 8.5 median; the stop count stayed at 49.

Where real race times fall in the simulated distribution (10 equal bins; a calibrated model puts 53 in each):

| Bin (share of simulations faster than the real time) | 0-10% | 10-20% | 20-30% | 30-40% | 40-50% | 50-60% | 60-70% | 70-80% | 80-90% | 90-100% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Drivers | 30 | 37 | 29 | 39 | 82 | 55 | 51 | 78 | 65 | 67 |

59% of real times are slower than the simulated median: the simulator is slightly optimistic about race pace.

Stop-count confusion (rows: what most of the top ten did; columns: model recommendation):

| | model 1-stop | model 2-stop | model 3-stop |
|---|---:|---:|---:|
| teams 1-stop | 31 | 9 | 0 |
| teams 2-stop | 18 | 18 | 0 |
| teams 3-stop | 3 | 4 | 0 |

**Undercuts.** The 157 real undercuts in dry races (a car within 3 s stopping first, the car ahead within 3 laps)
are predicted inside the backtest: the two-car simulation uses the tyre model refitted without that race, and
both cars run at their Team Pace forecast from the season's earlier rounds when both have one (109 of 157;
otherwise equal pace).

Without correction the simulation over-rated a one-lap cover (predicted 45% success, real 34%) and under-rated a
three-lap one (60% against 75%). Each attempt's real change in gap, less the model's noise-free one, is close to a
line in the laps between the stops: by robust regression (Huber, then Tukey's bisquare, so slow stops and spins
carry no weight) the car behind loses **1.9 s** at the stops and gains **1.2 s** per lap of cover. Plausible
causes: the car ahead pushes on its in-lap, and the car behind had been held up in dirty air, its pace hidden
until it is in clean air. The line is added to undercuts in the app (`sim/undercut.py`, `UndercutCorrection`)
and, in the backtest, refitted without each held-out race.

With it, the predicted success by cover is 39% / 50% / 63% against a real 34% / 57% / 75% (from 45% / 50% / 60%).
The calls themselves barely moved: **60%** right (Brier 0.241, was 61% and 0.241), against 54% for "the car ahead
keeps the place" and 47% for "the car that pits first wins"; on the 109 with pace known, 63% (Brier 0.228, was
65% and 0.230). The correction makes the probabilities more honest more than it makes the calls better.

## 7. Limitations

- The tyre model still expects more wear than happens on long stints (30-45 laps in: 1.05 s against 0.83 s),
  though half the earlier gap. LightGBM is more accurate per lap (0.948 s), but it has no tyre curve the
  simulator could use.
- The simulated spread of race times is slightly wide (81.8% inside the 80% range), and 59% of real times are
  slower than the simulated median.
- A single simulated race can swing a long way (tens of seconds between plans), mostly because each compound's
  pace offset is uncertain by about 0.85 s a lap and is drawn independently per compound.
- **Stop counts often differ** from what teams did, mostly where a safety car fell at a convenient moment:
  teams react to the safety car that happened; the simulator's plans react only to the safety cars it draws,
  and the recommendation averages over them.
- 2026 has one race per circuit so far, so 2026 circuit curves lean heavily on the 2023-25 season spread and
  the era average. Its fitted early-stint slopes are slightly negative: the new tyres take several laps to come
  in, which the model reads as negative wear.
- Fuel effect and cliff breakpoints are fitted once per era on all races, so held-out races share them with
  training (mild optimism).
- Wet races are excluded entirely.
