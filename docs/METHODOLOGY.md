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

Drivers who plan a long stint drive it more gently. For every stint with at least 8 clean laps the pipeline
measures its wear rate (after removing that race's cliff term and warm-up lap) and fits

```
slope = b[circuit, compound] * exp(-m * (planned_length - 20) / 10)
```

with a 200-resample bootstrap over races. `m` is used only if its 95% interval excludes 0. It does not:
the intervals are -0.22 to 0.34 (2023-25) and -0.03 to 0.20 (2026), so `m = 0` in both eras and the simulator
applies no length effect. The mechanism stays in place (wear multiplied by the clipped factor) so that a
measurable effect would be used once the data show one.

## 4. Race simulator

A vectorised Monte Carlo simulator runs each candidate strategy over 2,000 simulated races:

- lap time = base pace + tyre model + fuel + warm-up + lap-to-lap noise;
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

What the simulator does **not** model: overtaking and track position, traffic, and gap compression behind the safety car (why paddock
rules of thumb put the safety-car pit discount nearer 50% than the 10% measured here for a single car).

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
| Pitwall Bayesian tyre model (used for strategy) | 1.026 s | 1.452 s |
| LightGBM challenger (no tyre curve; not used for strategy) | 0.948 s | 1.383 s |

The goal for this version was to beat the linear wear rate. **It did not**: the error fell from 1.037 s (the
earlier empirical-Bayes model) to 1.026 s, still above 1.018 s. By laps into the stint, the model is level with the linear
rate up to 10 laps, better from 10 to 20, and worse beyond 20, because it expects more wear on long stints
than happens:

| Laps into the stint | Held-out laps | Measured slowdown | Model predicts | Model error | Linear error |
|---|---:|---:|---:|---:|---:|
| 0-5 | 18,848 | -0.10 s | 0.01 s | 0.763 s | 0.759 s |
| 5-10 | 16,592 | 0.22 s | 0.25 s | 0.917 s | 0.913 s |
| 10-15 | 13,804 | 0.47 s | 0.49 s | 0.978 s | 0.992 s |
| 15-20 | 10,330 | 0.60 s | 0.76 s | 1.046 s | 1.083 s |
| 20-30 | 10,676 | 0.64 s | 1.10 s | 1.271 s | 1.255 s |
| 30-45 | 4,070 | 0.83 s | 1.61 s | 1.630 s | 1.538 s |
| 45+ | 802 | -0.06 s | 2.64 s | 3.721 s | 3.147 s |

**Strategy and calibration**

| Check | Result |
|---|---|
| Stop count matches what most of the top ten did | **58%** of races (48 of 83 with a recorded top ten) |
| Recommended first stop vs top-ten median first stop | 9.9 laps apart on average, 7.5 laps median |
| Real race times inside the simulated 80% range | **82.7%** of 533 drivers (441; target band 75-85%, ideal 80%) |

Calibration was 67% before this version: the simulated ranges were far too narrow. Persistent lap noise and
predictive tyre draws widened them; with tyre wear floored at zero (no draw has a tyre getting faster with
age) they sit at 82.7%, inside the 75-85% target and slightly wide.
Where real race times fall in the simulated distribution (10 equal bins; a calibrated model puts 53 in each):

| Bin (share of simulations faster than the real time) | 0-10% | 10-20% | 20-30% | 30-40% | 40-50% | 50-60% | 60-70% | 70-80% | 80-90% | 90-100% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Drivers | 36 | 36 | 30 | 70 | 83 | 45 | 39 | 73 | 65 | 56 |

The fast end is under-filled (the ranges are a little wide on that side), and 52% of real times are slower
than the simulated median (close to centred).

Stop-count confusion (rows: what most of the top ten did; columns: model recommendation):

| | model 1-stop | model 2-stop | model 3-stop |
|---|---:|---:|---:|
| teams 1-stop | 24 | 15 | 1 |
| teams 2-stop | 10 | 24 | 2 |
| teams 3-stop | 2 | 5 | 0 |

## 7. Limitations

- The tyre model is **still not** more accurate than a single linear wear rate on unseen races (1.026 s against
  1.018 s). The loss is on long stints: 30-45 laps into a stint it predicts 1.61 s of slowdown against 0.83 s
  measured. That fits drivers saving tyres on long stints, or teams only running long stints on tyres that are
  lasting, but the stint-length effect could not be separated from zero, so it is not applied. LightGBM does
  better on this test, but it has no tyre curve the simulator could use.
- The simulated spread of race times is slightly wide (82.7% inside the 80% range), mostly on the fast side.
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
