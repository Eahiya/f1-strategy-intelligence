# Bayesian tyre model and calibrated simulator: design

Date: 2026-12-04. Status: draft for approval.

## Why

Pitwall is a portfolio piece for ML and data-science roles, and its Model Report states two weak results plainly:

1. On held-out races, the tyre model loses to a single linear wear rate at predicting lap-by-lap slowdown within
   a stint. The figures are mean absolute error (MAE): 1.037 s against 1.018 s. LightGBM scores 0.948 s and "no
   wear" scores 1.069 s.
2. Only 67% of real race times land inside the simulator's 80% range.

The goal is to fix both with methods a reviewer would recognise as sound (hierarchical Bayesian pooling, a
correlated-noise simulator), and to keep reporting the results honestly whichever way they come out.

## What the data says (recon, 2026-12-04)

- **The tyre curve's shape is right; its estimates don't carry over to unseen races.** Scored on the races it
  was fitted on, the model beats the linear rate (MAE 0.889 s against 1.000 s, 75,122 laps). Out of sample it
  loses. Circuits with one or two races lean too hard on their own noisy estimate. The empirical-Bayes weights
  come from a method-of-moments tau², and the bootstrap over 1-3 races per circuit is unstable.
- **Wear is over-predicted on long stints, and the error grows with stint age.**

  | Laps into stint | Real slowdown | Model | Linear rate |
  |---|---|---|---|
  | 20-30 | 0.65 s | 1.01 s | 0.57 s |
  | 30-45 | 0.83 s | 1.29 s | 0.88 s |
  | 45+ | -0.07 s | 1.04 s | 1.25 s |

  The model's mean bias is +0.17 s, against 0.0 for the linear rate. Drivers who plan a long stint manage
  their tyres.
- **Lap noise persists from lap to lap.** Within-stint residuals are autocorrelated: 0.42 at lag 1, 0.27 at
  lag 2, 0.17 at lag 3, 0.08 at lag 5 and about 0 at lag 10, with a residual sd of 0.64 s. The simulator draws
  each lap's noise independently, so its race-time spread is too narrow. AR(1) with phi ≈ 0.5 inflates the
  variance of a 20-lap sum by about (1+phi)/(1-phi) ≈ 3x.

## Goals

- **G1:** held-out lap-delta MAE below the linear baseline. The target is < 1.018 s on the same 84-race
  leave-one-race-out (LORO) test, with the baselines unchanged.
- **G2:** calibration between 75% and 85% of real race times inside the simulated 10th to 90th percentile,
  with the same 533-driver test.
- **G3:** strategy quality must not regress. Stop-count accuracy must stay at or above 54% (currently 57%), and
  the first-stop median error must stay at or below 8 laps (currently 7).
- **G4:** the live API stays light. Vercel installs only fastapi, pydantic, numpy, pandas and pyarrow. The API
  response shapes stay as they are, so the frontend needs only wording changes.

## Non-goals

- A lap-level Bayesian model over all 79k laps (approach B, rejected).
- In-race reactions to safety cars (a separate later item).
- Changes to the optimizer's search, the cleaning rules, or the data sources.

## Anti-goals: what would make this a failure even if the numbers improve

- **Tuning on test races.** Every parameter used to predict a held-out race must be estimated without that
  race. In practice everything is estimated inside `fit_model(..., exclude_session=sk)`.
- **Shipping a JAX/NumPyro dependency to the live API.**
- **Hiding a miss.** If G1 or G2 is not met, the report, README and methodology say so with the numbers.
- **A backtest too slow to re-run.** The full pipeline `--stage backtest` must stay under about 90 minutes
  on this container.

## Approaches considered

- **A. Bayesian hierarchy over the per-race fits (chosen by the user).** Keep `fit_race`, which gives each
  race and compound its offset, b1 and b2 with standard errors. Put a hierarchical model over those estimates:
  race, then circuit, then Pirelli grade, then era label, fitted with NumPyro NUTS. It is small and fast (at
  most hundreds of latent values per parameter), so 84 LORO refits stay practical. Wear gets a stint-length
  (tyre management) term, and the simulator gets AR(1) lap noise.
- **B. A lap-level Bayesian model** on all 79k laps with stint-level effects. The most complete, but each fit
  is far slower, so the LORO backtest becomes hours long and fragile. Rejected.
- **C. Keep empirical Bayes and tune the shrinkage** (cross-validated tau). The cheapest, but it drops the
  Bayesian story the portfolio is meant to show. Rejected.

## Design

### 1. Hierarchical pooling (replaces the empirical-Bayes block and the bootstrap in `model/degradation.py`)

The model is fitted per era, separately for each parameter p in (offset, b1, b2):

```
y_r      ~ Normal(theta_r, se_r)              # per-race estimate from fit_race, with its standard error
theta_r  ~ Normal(mu_circuit, sigma_season)   # real race-to-race variation at a circuit (weather, compound year)
mu_circuit ~ Normal(mu_grade, tau_circuit)    # circuit-and-compound mean
mu_grade   ~ Normal(mu_label, tau_grade)      # Pirelli grade (C1..C6) within its Soft/Medium/Hard label
mu_label   ~ Normal(0, wide)                  # era-level label mean
sigma_season, tau_circuit, tau_grade ~ HalfNormal(scale set per parameter from the data's spread)
```

- **What feeds the model.** Only the per-race entries that pass today's filters (≥ 3 stints and ≥ 20 laps) are
  used. For offsets, only entries with `offset_valid` are used (yesterday's fix).
- **Grades.** A grade seen in fewer than 40 stints in the era folds into its label, as `MIN_KEY_STINTS` does
  today.
- **What gets exported.**
  - `circuits[era][circuit][label][p]`: the posterior mean of mu_circuit.
  - `global[era][key][p]`: the posterior mean of mu_grade (and of mu_label for each label key).
  - `bootstrap[era][circuit][label]`: replaced by posterior predictive draws for the next race,
    theta_new ~ Normal(mu_circuit, sigma_season), as rows of [offset, b1, b2]. The JSON key and shape stay the
    same, so the simulator and API need no change. Each draw is one posterior sample.
- **The 80% band changes meaning.** The bands on the Tyre Model screen become "where the next race at this
  circuit is likely to fall" rather than bootstrap spread. The UI wording changes to say so.
- **`weight_local`.** It stays in the API and is defined as the posterior shrinkage,
  1 - Var(mu_circuit | data) / tau_circuit², clipped to [0, 1]. The builder may choose a different but
  documented definition with the same meaning ("share of the estimate that comes from this circuit").
- **Circuits with few stints.** Every circuit with any eligible race gets its own posterior; the hierarchy
  does the shrinking. `MIN_CIRCUIT_STINTS` is removed. A circuit with no eligible race for a label still falls
  back to the grade or label pool through `compound_params`, unchanged.
- **Breakpoints** stay fixed per era and grade, as fitted today. The fuel effect and warm-up are unchanged.
- **Determinism.** A fixed PRNG seed is derived from (era, parameter, excluded session), so re-runs reproduce
  the same artifacts.

### 2. Stint-length tyre management

- **The term.** Wear per lap is scaled by the planned stint length L (laps on that set, out-lap to in-lap):
  `slope multiplier = exp(-m_era * (L - L_ref) / 10)`, with L_ref = 20 laps. It applies to both b1 and b2.
- **Estimating it.** m_era is estimated once per era from clean stints. The estimate uses each stint's own
  wear slope relative to its circuit-and-compound's slope, with fixed effects for circuit and compound, so
  that hard-tyre circuits with long stints don't masquerade as management. This happens inside `fit_model`,
  so the LORO backtest excludes the held-out race automatically.
- **Where it applies:**
  - The simulator uses each stint's planned length from the strategy.
  - `_model_pred` in the backtest uses the test stint's actual length. That length is part of the plan, like
    the compound, and not an outcome; the methodology says so explicitly.
  - The API's degradation curve shows the curve for a reference 20-lap stint and gives m_era with a sentence
    of explanation. An interactive stint-length control is out of scope.
- **If the term doesn't help.** If m_era comes out indistinguishable from 0 (95% interval includes 0) or
  makes held-out MAE worse, it is set to 0 and the result is reported. The builder decides on held-out MAE,
  measured on training folds only, not on the final test numbers.

### 3. Correlated lap noise and race-level spread (simulator calibration)

- **AR(1) lap noise.** `Scenarios.noise` becomes a stationary AR(1) series per simulated race:
  `e_1 = z_1`, `e_t = phi*e_{t-1} + sqrt(1-phi²)*z_t`, so the marginal sd per lap stays `resid_sd`.
  - phi_era is estimated in `fit_model` from within-stint residual autocorrelation (lag 1, or a lag-1..5 AR(1)
    fit) on the training races.
  - It is exported as `model["noise_ar1"][era]`.
  - The AR series is generated once per scenario set, so common random numbers still hold across plans.
- **Race-level pace spread (only if needed).** After AR(1), if training-fold coverage is still below 75%, add
  one race-level term sigma_race_era: a per-simulated-race pace shift shared by all laps. It is estimated from
  training races as the residual spread of real race time against the simulated mean, net of the simulated
  spread.
  - Because it is common across plans under common random numbers, it widens ranges without changing
    rankings.
  - It is exported as `model["race_pace_sd"][era]` and defaults to 0.
- **Measuring calibration.** The calibration metric is unchanged. Each driver's base pace still comes from that
  race's own fit, as today: calibration tests the simulator's lap-to-lap and race-level spread, not how well a
  driver's speed is known in advance. The methodology says this. The probability integral transform (PIT)
  histogram of real race times within their simulated distribution is added to backtest.json
  (`calibration.pit_hist`, 10 bins), so the Model Report can show whether misses are too narrow or biased.

### 4. Packaging and CI

- **Fitting dependencies.** numpyro and jax go in a new `backend/requirements-fit.txt`, used by the pipeline
  and the engine tests. They do not go in `pyproject.toml`, which the live API installs, and not in the legacy
  `requirements.txt`.
- **Python version.** Fitting runs on Python 3.12, because current jax needs ≥ 3.12. The engine venv and the
  `engine-tests` CI job move to 3.12, which also resolves the deferred "CI tests a different Python than
  Vercel" minor. The legacy `test-backend` job is untouched.
- **Runtime.** It still needs only numpy and pandas. `serve.py` → `runtime` → `sim` must not import numpyro or
  jax, and `test_serve.py` keeps guarding that.

### 5. Reporting

- **Backtest output.** backtest.json keeps its keys and adds `calibration.pit_hist` and a lap-delta error
  table by stint-age bucket (`lap_delta_by_age`) for the model and the linear baseline.
- **Model Report.** It gains a small PIT histogram and the age-bucket table. Its limitations list updates
  automatically (`limitations()`).
- **Docs.** METHODOLOGY.md sections 3, 4, 6 and 7 and the README results and limitations are rewritten from the
  new numbers, including any goal that was missed.

## Testing (what must be pinned)

- **Hierarchy recovers known structure.** Synthetic per-race estimates from known circuit means, season spread
  and SEs. The posterior mean lands within tolerance. A circuit with one noisy race is pulled toward its grade
  mean, and one with many precise races is not.
- **No leakage.** A fold's model excludes the held-out race. This is already tested; extend it to m_era and
  phi_era.
- **Offsets.** Unidentified offsets never enter the hierarchy or the predictive draws. Keep yesterday's tests.
- **Management term.** It is recovered from synthetic stints whose slope falls with planned length. It is 0
  when the slope doesn't depend on length.
- **AR(1) noise:**
  - phi is recovered from a synthetic AR(1) lap table.
  - The simulator's noise has marginal sd `resid_sd` and the right lag-1 correlation.
  - Common random numbers hold: two plans see identical noise.
- **Coverage.** On a synthetic race generated by the simulator's own process, about 80% of draws land inside
  10-90 (a sanity check of the metric code).
- **Light runtime.** `test_serve.py` imports keep jax and numpyro out of the runtime path.
- **Full checks.** Full suite green, `frontend/scripts/smoke.mjs` green in both eras, and the production build
  compiles.

## Review focus (failure modes the tests above don't pin)

1. **A circuit or label with a single eligible race in an era** (every 2026 circuit). The posterior must still
   be finite and shrink sensibly, with no NaN draws or divergences turning into garbage.
2. **NUTS convergence.** Record divergences and r-hat per fit in the pipeline log. A fit with r-hat > 1.05 or
   more than 1% divergences fails loudly instead of exporting.
3. **Very short races or plans** (stint L < 5), where the management multiplier must stay bounded. Clip the
   multiplier to [0.5, 1.5].
4. **The optimizer with the management term.** It must not discover "absurdly long stints are free" plans.
   max_stint caps still apply. Check that the recommended plans for all 45 era/circuit pairs stay legal and
   plausible.
5. **Runtime budget.** Measure the 84-fold backtest time before running it all; JAX recompiles if array shapes
   change per fold. Pad to fixed shapes, or accept the compile cost, only if the total stays under the budget.

## Left to the builder

- NUTS settings (chains, warmup, samples) within the time budget, and the exact HalfNormal scales.
- The exact estimator for phi (lag-1 moment or a short AR fit) and for m_era (pooled weighted regression).
- Whether sigma_race_era is needed at all, decided on training-fold coverage.
- Code organisation: a new `model/hierarchy.py` is the expected home for the NumPyro model, and
  `model/noise.py` for phi and sigma_race.
