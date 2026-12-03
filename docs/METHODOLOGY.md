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

### Pooling across races and circuits

A single race gives a noisy estimate, so each circuit's parameters are shrunk toward the era average for the
same Pirelli grade with an empirical-Bayes weight:

```
w = tau² / (tau² + se²)        estimate = w * circuit_mean + (1 - w) * era_grade_mean
```

`se²` is the sampling error of the circuit estimate (from the per-race fits), `tau²` the true spread between
circuits (method of moments). A race only contributes a compound with at least 3 stints and 20 clean laps on it;
a circuit needs 8 stints on a compound before it gets its own curve; a grade seen in fewer than 40 stints in an
era (C6) falls back to its Soft/Medium/Hard label. The 80% bands on the Tyre Model screen come from re-fitting on
bootstrap-resampled races, and the simulator draws its tyre parameters from those same resamples.

## 4. Race simulator

A vectorised Monte Carlo simulator runs each candidate strategy over 2,000 simulated races:

- lap time = base pace + tyre model + fuel + warm-up + lap-to-lap noise (the circuit's residual spread);
- safety cars and virtual safety cars arrive at each circuit's measured rate (Poisson) for its measured length,
  at random laps; neutralised laps are 1.44x (SC) and 1.17x (VSC) slower;
- a pit stop costs the circuit's measured green-flag pit loss, or 0.90x that under a safety car (the ratio of
  measured safety-car to green pit losses, pooled over all races);
- every strategy sees the **same** random races (common random numbers), so differences between plans are not
  noise between draws.

The optimizer enumerates legal 1 to 3 stop plans (at least two dry compounds, stints within each tyre's observed
life), pre-screens them with closed-form stint costs, simulates the best candidates and refines pit laps by ±1-2
laps. Plans less than 0.5 s apart on average are reported as a tie.

What the simulator does **not** model: overtaking and track position, traffic, tyre-saving driving, team
reactions to a safety car that has actually happened, and gap compression behind the safety car (why paddock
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

Two quantities are not fully held out: the fuel effect and the cliff breakpoints are fitted once per era on all
races, and circuit facts (pit loss, safety-car rate) include the held-out race. Both make the results mildly
optimistic.

## 6. Results

Leave-one-race-out over the 84 dry races (`backtest.json`).

**Tyre wear: error predicting lap-by-lap slowdown within a stint (75,122 held-out laps; lower is better)**

| Model | Mean absolute error | RMSE |
|---|---:|---:|
| No wear (predict no change) | 1.069 s | 1.439 s |
| Single linear wear rate per compound | **1.018 s** | 1.402 s |
| Pitwall tyre model (used for strategy) | 1.037 s | 1.491 s |
| LightGBM challenger (no tyre curve; not used for strategy) | 0.948 s | 1.383 s |

**Strategy**

| Check | Result |
|---|---|
| Stop count matches what most of the top ten did | **57%** of races (47 of 83 with a recorded top ten) |
| Recommended first stop vs top-ten median first stop | 9.6 laps apart on average, 7 laps median |
| Real race times inside the simulated 80% range | **68%** of 533 drivers (a calibrated model would give 80%) |

Stop-count confusion (rows: what most of the top ten did; columns: model recommendation):

| | model 1-stop | model 2-stop | model 3-stop |
|---|---:|---:|---:|
| teams 1-stop | 30 | 10 | 0 |
| teams 2-stop | 15 | 17 | 4 |
| teams 3-stop | 2 | 5 | 0 |

## 7. Limitations

- The tyre model is **not** more accurate than a single linear wear rate at predicting lap-by-lap change on
  unseen races. Within-stint wear is small next to lap-to-lap noise, and long stints flatten out (drivers manage
  tyres) more than a fitted curve expects. LightGBM does better on this test, but it has no tyre curve the
  simulator could use.
- The simulated spread of race times is **too narrow**: fewer real race times land inside the 80% range than
  should. The simulator leaves out traffic, incidents and strategy reactions, which all widen real outcomes.
- **Stop counts often differ** from what teams did, mostly where a safety car fell at a convenient moment:
  teams react to the safety car that happened; the simulator averages over ones that might.
- 2026 has one race per circuit so far, so 2026 circuit curves lean heavily on the era average. Its fitted
  early-stint slopes are slightly negative: the new tyres take several laps to come in, which the model reads as
  negative wear.
- Wet races are excluded entirely.
