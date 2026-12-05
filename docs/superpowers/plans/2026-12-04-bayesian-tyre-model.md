# Bayesian Tyre Model and Calibrated Simulator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the tyre model beat the linear wear-rate baseline on held-out races, and bring simulator calibration to 75-85%. Do it with a hierarchical Bayesian pooling model, a stint-length tyre-management term and AR(1) lap noise.

**Architecture:**
- **Pooling.** Per-race OLS fits (`fit_race`, unchanged) feed a NumPyro hierarchy (race, circuit, grade, label) fitted offline in `fit_model`. Its posterior means and next-race predictive draws are written into the same `model.json` keys the runtime reads today.
- **Two new era-level scalars**, also estimated inside `fit_model` so leave-one-race-out excludes the test race automatically:
  - `management[era]` scales wear by planned stint length;
  - `noise_ar1[era]` makes simulated lap noise persistent.
- **Light runtime.** The simulator applies both scalars with numpy only.

**Tech Stack:** Python 3.12, numpy/pandas, NumPyro + JAX (fitting only), pytest, React (Model Report and Tyre Model wording).

**Spec:** `docs/superpowers/specs/2026-12-04-bayesian-tyre-model-design.md`

## Global Constraints

**Targets:**
- G1: held-out lap-delta MAE < 1.018 s (the linear baseline), on the same 84-race LORO test with the baselines unchanged.
- G2: calibration (share of real race times inside the simulated 10th to 90th percentile) between 75% and 85%, over the 533 drivers.
- G3: stop-count accuracy ≥ 54%, and first-stop median error ≤ 8 laps.

**Runtime and packaging:**
- The live API installs only fastapi, pydantic, numpy, pandas and pyarrow. `pyproject.toml` dependencies are unchanged.
- `serve.py` → `runtime` → `sim/*` must never import jax or numpyro.
- API response shapes are unchanged. The `bootstrap` key and its `[[offset, b1, b2], ...]` rows stay.

**Honesty:**
- Every parameter used to predict a held-out race is estimated inside `fit_model(..., exclude_session=sk)`. Nothing is tuned on test races.
- Goals that are missed are reported with numbers in the Model Report, README and METHODOLOGY.

**Fitting:**
- Full `--stage backtest` must take ≤ 90 minutes on this container.
- NUTS fails loudly (raises) when r-hat > 1.05 or divergences > 1% of draws.
- The management multiplier is clipped to [0.5, 1.5], with L_ref = 20 laps.
- Fitting dependencies live in `backend/requirements-engine.txt` on Python 3.12. The legacy `requirements.txt` and its `test-backend` CI job are untouched.

**Commits:** each ends with:
```
Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_015mbSKWRixsygS2HUpu16xc
```
No model identifiers appear in commits or docs.

## Review Focus

1. **A circuit or label with exactly one eligible race in an era** (every 2026 circuit) must give finite posterior means and finite predictive draws, shrunk toward its grade. Pinned in Task 1 (`test_single_race_circuit_is_finite_and_shrunk`).
2. **Plans with very short or very long stints:** the management multiplier stays inside [0.5, 1.5] and never makes wear negative-signed relative to the curve. Pinned in Task 3 (`test_wear_multiplier_is_clipped`).
3. **The optimizer with management on:** every era/circuit pair still returns a legal plan with no stint above max_stint. Pinned in Task 3 (`test_optimizer_plans_stay_legal_with_management`).
4. **Common random numbers survive AR(1) noise:** two plans compared on the same scenarios see identical noise paths. Pinned in Task 4 (`test_ar1_noise_is_shared_across_plans`).
5. **Folds missing a circuit's only race:** the hierarchy still runs, and the circuit falls back through `compound_params` without KeyError. Pinned in Task 2 (`test_fold_without_circuits_only_race_falls_back`).

---

### Task 1: Hierarchy module and Python 3.12 fitting environment

**Files:**
- Create: `backend/requirements-engine.txt`, `backend/strategy_engine/model/hierarchy.py`, `backend/strategy_engine/tests/test_hierarchy.py`
- Modify: `.github/workflows/engine.yml` (python-version `'3.12'`, `pip install -r backend/requirements-engine.txt`, add `backend/requirements-engine.txt` to both `paths` filters)
- Recreate: `backend/venv` on `/usr/bin/python3.12`. The venv is gitignored, so check that with `git check-ignore backend/venv`.

**Interfaces:**
- Produces:
  ```python
  @dataclass
  class HierFit:
      circuit_mean: Dict[Tuple[str, str], float]   # (circuit, label) -> posterior mean of mu_circuit
      weight_local: Dict[Tuple[str, str], float]   # 1 - Var(mu_circuit|data)/E[tau_circuit²], clipped [0,1]
      group_mean: Dict[str, float]                 # key (grade like "C3" or label like "HARD") -> posterior mean
      draws: Dict[Tuple[str, str], np.ndarray]     # (circuit, label) -> (n_draws,) next-race predictive theta_new
      rhat_max: float
      divergence_frac: float

  class HierarchyConvergenceError(RuntimeError): ...

  def fit_hierarchy(obs: pd.DataFrame, seed: int, n_draws: int = 400) -> HierFit
  ```
- `obs` has one row per (race, circuit, label) with columns `circuit, label, key, y, se`. `key` is the grade, or the label when the grade is folded.
- Label means are reported in `group_mean` under the label name.

- [ ] **Step 1: Build the 3.12 venv and pin the fitting dependencies.**
  - Create `python3.12 -m venv backend/venv` (move the old one aside first).
  - Install numpy, pandas, pyarrow==23.0.1, scikit-learn, lightgbm, fastapi, pydantic, httpx, pytest, numpyro, jax, choosing versions that resolve together on 3.12.
  - Write the exact versions to `backend/requirements-engine.txt`.
  - Run: `cd backend && venv/bin/pytest strategy_engine/tests -q`
  - Expected: 95 passed. If not, fix the pins only, never the code.
- [ ] **Step 2: Write the failing tests.** Generate synthetic `obs` from known values: era label mean 0.05, grade C2 = 0.04 and C3 = 0.06, tau_circuit 0.01, sigma_season 0.005, and se per race drawn from 0.002 to 0.02. Tests:
  - `test_recovers_group_and_circuit_means`: `|group_mean['C3'] - 0.06| < 0.006`, and each circuit with ≥ 4 races has mean error < 0.008.
  - `test_noisy_single_race_is_shrunk_more_than_precise_circuit`: a circuit with one race at se 0.05 has `weight_local` < 0.3, and a circuit with 6 races at se 0.002 has `weight_local` > 0.7.
  - `test_single_race_circuit_is_finite_and_shrunk`: one race, y = 0.2, against a grade mean of about 0.06. The posterior mean is finite and lies strictly between 0.06 and 0.2, and all draws are finite.
  - `test_predictive_draws_reflect_season_spread`: with sigma_season 0.02 and tiny se, `np.std(draws) > 0.012` for a 6-race circuit.
  - `test_reproducible_with_seed`: two calls with the same seed give identical `circuit_mean`.
- [ ] **Step 3: Run them.**
  - Run: `venv/bin/pytest strategy_engine/tests/test_hierarchy.py -q`
  - Expected: FAIL with ImportError (no `hierarchy` module).
- [ ] **Step 4: Implement `fit_hierarchy`.**
  - Use NumPyro NUTS on the spec's model: y ~ N(theta_r, se); theta_r ~ N(mu_c, sigma_season); mu_c ~ N(mu_key, tau_circuit); mu_key ~ N(mu_label, tau_grade); mu_label ~ N(median(y), 10·sd(y)+1e-3).
  - Use HalfNormal scales of sd(y) for all three spreads, and a non-centred parameterisation for theta_r and mu_c.
  - Run 2 chains with `chain_method="sequential"`, 400 warmup and 400 samples. Get the PRNG key from `seed`.
  - Draws: `theta_new = mu_c + sigma_season·z`, thinned or resampled to `n_draws`.
  - Raise `HierarchyConvergenceError` when r-hat > 1.05 or divergences > 1%.
  - Call `numpyro.set_host_device_count` before nothing else; keep jax on CPU with x64 enabled.
- [ ] **Step 5: Run the tests.**
  - Run: `venv/bin/pytest strategy_engine/tests/test_hierarchy.py -q`
  - Expected: 5 passed, each under 20 s.
  - Then run the full suite. Expected: 100 passed.
- [ ] **Step 6: Commit.**
  - Files: requirements-engine.txt, hierarchy.py, test_hierarchy.py, engine.yml.
  - Message: `feat(model): NumPyro hierarchy over per-race tyre estimates; engine on Python 3.12`

### Task 2: Use the hierarchy in `fit_model` (replace empirical Bayes and bootstrap)

**Files:**
- Modify: `backend/strategy_engine/model/degradation.py`:
  - remove `MIN_CIRCUIT_STINTS`, `_pool`, the EB block and the bootstrap loop;
  - keep `_circuit_estimate`'s callers only if still used.
- Modify: `backend/strategy_engine/tests/test_degradation.py`, `backend/strategy_engine/tests/test_light_runtime` (see Step 2).
- Test: `backend/strategy_engine/tests/test_degradation.py`.

**Interfaces:**
- Consumes: `fit_hierarchy`, `HierFit`, `HierarchyConvergenceError` (Task 1).
- Produces the same `model` dict keys as today:
  - `circuits[era][c][label] = {offset, b1, b2, breakpoint, weight_local, n_stints, key}`;
  - `global[era][key]`;
  - `bootstrap[era][c][label] = [[offset, b1, b2] × n_draws]`.
  - Each row combines draw i from each parameter's predictive.
  - Where a parameter has no valid observations (offsets with all `offset_valid` false), the row uses the group mean.
- `fit_model(laps, facts, exclude_session=None, n_boot=200, cache=None)` keeps its signature. `n_boot` now means the number of predictive draws.
- The seed is `hash((era, p, exclude_session or 0)) % 2**31`, made stable with `zlib.crc32` of the string.

- [ ] **Step 1: Write the failing tests.**
  - `test_noisy_single_race_circuit_now_has_its_own_shrunk_curve`: rewrite `test_circuit_with_few_stints_on_a_compound_uses_the_pool`. Circuit z's SOFT exists in `circuits`. Its offset lies strictly between z's raw −3.0 and the era SOFT pool (or 0 when only z has SOFT). Its `weight_local` < 0.5.
  - `test_fold_without_circuits_only_race_falls_back`: with `exclude_session` set to z's only race, `"z" not in circuits[era]` or `"SOFT" not in circuits[era]["z"]`, and `compound_params(model, facts["2023-2025"]["z"], "2023-2025", "z", "SOFT")` returns a dict without raising.
  - `test_bootstrap_rows_are_predictive_draws`: `len(bootstrap[...]["MEDIUM"]) == n_boot`, every row has 3 finite numbers, and the spread of b1 is > 0.
  - Keep all existing degradation tests passing unchanged. Record a ruling for any assertion that encodes the removed empirical-Bayes rule.
- [ ] **Step 2: Run.**
  - Run: `venv/bin/pytest strategy_engine/tests/test_degradation.py -q`
  - Expected: the new tests FAIL (SOFT missing for z; draws are bootstrap-based).
- [ ] **Step 3: Implement.**
  - Build `obs` per era and parameter from the same per-race entries as today: the filters, `offset_valid` for offsets, and the folded keys.
  - Call `fit_hierarchy` and write its outputs into the existing keys. `global[era][key]` takes `group_mean[key]`, keeping `breakpoint` and `n_stints`.
  - Log the hierarchy diagnostics, era, parameter and time per fit to stdout with the `[pipeline]` prefix.
  - Add `test_serve.py`'s guard for jax and numpyro: after `import strategy_engine.serve`, assert `"jax" not in sys.modules and "numpyro" not in sys.modules`. `fit_model` must import `hierarchy` lazily inside the function.
- [ ] **Step 4: Run.**
  - Run: `venv/bin/pytest strategy_engine/tests -q`
  - Expected: all passed.
- [ ] **Step 5: Time one real fold.**
  - Run `fit_model(laps, facts, exclude_session=<any>, n_boot=400, cache=cache)` twice on the real artifacts and print both wall times.
  - Expected: the second call takes ≤ 40 s.
  - If not, reduce warmup and samples to 300/300, or pad the arrays to fixed shapes per era and parameter to avoid recompiles. Record a ruling.
- [ ] **Step 6: Commit.** `feat(model): hierarchical Bayesian pooling replaces empirical Bayes and bootstrap`

### Task 3: Stint-length tyre management

**Files:**
- Create: `backend/strategy_engine/model/management.py`, `backend/strategy_engine/tests/test_management.py`
- Modify:
  - `backend/strategy_engine/sim/simulator.py`: add `wear_multiplier`, a `management` field on `SimContext`, and use it in `simulate`.
  - `backend/strategy_engine/model/degradation.py`: call the estimator and write `model["management"][era]`.
  - `backend/strategy_engine/eval/backtest.py`: add a `stint_len` column in `stint_deltas` and use it in `_model_pred`.
  - `backend/strategy_engine/runtime.py`: add `management_per_10_laps` to the degradation response, plus a sentence field.

**Interfaces:**
- `estimate_management(clean: pd.DataFrame, fits: Dict[int, RaceFit], bps: Dict[str, int], fuel: float) -> Tuple[float, Tuple[float, float]]` returns (m, 95% interval).
  - Per stint with ≥ 8 clean laps: the within-stint OLS slope of the fuel-corrected time on tyre age, with the stint length L = the raw stint's last lap − first lap + 1.
  - Fit `slope_s = b_cc · exp(−m(L−20)/10)`, with b_cc one value per (session's circuit, compound). Profile b_cc in closed form for each m on a grid of [−0.5, 1.0] in steps of 0.01, weighted by stint lap count.
  - The interval comes from 200 resamples over races, using `np.random.default_rng(0)`.
  - Return m = 0.0 when the interval contains 0.
- `wear_multiplier(stint_len: ArrayLike, m: float) -> np.ndarray` is `clip(exp(−m(L−20)/10), 0.5, 1.5)`, lives in `sim/simulator.py`, and uses numpy only.
- `model["management"] = {era: {"m": float, "ci": [lo, hi]}}`. The simulator reads `model.get("management", {}).get(era, {}).get("m", 0.0)`.

- [ ] **Step 1: Write the failing tests.**
  - `test_recovers_management_from_synthetic_stints`: make a lap table with `make_lap_table(stints_override=...)` giving stint lengths between 10 and 40, and multiply each stint's age slope by `exp(−0.3(L−20)/10)`. Expect `|m − 0.3| < 0.08`.
  - `test_management_is_zero_without_length_effect`: on the default `make_lap_table(n_races=6)`, m == 0.0.
  - `test_wear_multiplier_is_clipped`: `wear_multiplier([1, 20, 200], 0.5)` equals `[1.5, 1.0, 0.5]` to within 1e-9.
  - `test_simulator_applies_management`: using `tiny_model` with `model["management"] = {"2023-2025": {"m": 0.3}}`, a 40-lap MEDIUM stint loses less tyre time than with m = 0. Compare `lap_mean` sums with `resid=0` and `sc=0`.
  - `test_optimizer_plans_stay_legal_with_management`: `optimize` on `tiny_model` with m = 0.5 returns a ranked list whose every stint is ≤ max_stint and that has ≥ 1 stop.
  - `test_model_prediction_uses_stint_length`: `_model_pred` on two rows that differ only in `stint_len` (10 vs 40) with m = 0.3 gives a smaller delta for 40.
- [ ] **Step 2: Run.**
  - Run: `venv/bin/pytest strategy_engine/tests/test_management.py -q`
  - Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.**
  - Implement `estimate_management`, `wear_multiplier` and the simulator change: multiply the `b1·age + b2·hinge` term of each stint by `wear_multiplier(last − first + 1, ctx.management)`.
  - In `_model_pred`, multiply the wear part (not the warm-up adjustment) by `wear_multiplier(row.stint_len, m)`.
  - Add `stint_len` in `stint_deltas` from the raw `laps` stint span.
- [ ] **Step 4: Run.**
  - Run: `venv/bin/pytest strategy_engine/tests -q`
  - Expected: all passed.
- [ ] **Step 5: Commit.** `feat(model): stint-length tyre management in fit, simulator and backtest`

### Task 4: AR(1) lap noise

**Files:**
- Create: `backend/strategy_engine/model/noise.py`, `backend/strategy_engine/tests/test_noise.py`
- Modify:
  - `backend/strategy_engine/sim/simulator.py`: `draw_scenarios` makes AR(1) noise, and `SimContext` gains `ar1`.
  - `backend/strategy_engine/model/degradation.py`: writes `model["noise_ar1"][era]`.

**Interfaces:**
- `estimate_ar1(clean: pd.DataFrame, fits: Dict[int, RaceFit], bps: Dict[str, int], fuel: float) -> float`.
  - For each stint with ≥ 8 consecutive clean laps, compute residuals: the fuel-corrected time minus that race's per-race curve, `offset/b1/b2` from `fits[sk].params`, demeaned per stint.
  - Pool the autocorrelations ρ_k for k = 1..5 over stints.
  - Return the phi in [0, 0.95] that solves Σ_{k=1..5} phi^k = Σ_{k=1..5} ρ_k (bisection). It is 0.0 when that sum is ≤ 0.
- `ar1_noise(z: np.ndarray, phi: float) -> np.ndarray` in `sim/simulator.py`, numpy only:
  - `e[:, 0] = z[:, 0]`, then `e[:, t] = phi·e[:, t−1] + sqrt(1−phi²)·z[:, t]`;
  - `phi = 0` returns `z` unchanged.
- `model["noise_ar1"] = {era: float}`. The simulator reads `model.get("noise_ar1", {}).get(era, 0.0)`.

- [ ] **Step 1: Write the failing tests.**
  - `test_recovers_phi_from_synthetic_ar1_laps`: add AR(1) noise with phi 0.5 and sd 0.4 to a `make_lap_table(noise=0.0)` table, per driver stint. Expect `|estimate_ar1(...) − 0.5| < 0.07`.
  - `test_phi_is_zero_for_white_noise`: on `make_lap_table(noise=0.3)`, phi < 0.08.
  - `test_ar1_noise_keeps_marginal_sd_and_lag1`: for z of shape (20000, 60) and phi 0.5, the column sd of the output is in [0.97, 1.03] and the lag-1 correlation is in [0.47, 0.53].
  - `test_ar1_noise_is_shared_across_plans`: with `tiny_model`, `resid=0.5` and noise_ar1 0.5, two different strategies simulated on the same `draw_scenarios` output give identical `(times − deterministic part)` residual noise. Equivalently, `scen.noise` is reused and plan totals differ by exactly the deterministic plan difference when sc = 0.
  - `test_race_time_spread_grows_with_phi`: the sd of `simulate(...).total` with phi 0.5 is > 1.5× the sd with phi 0, at `resid=0.5`.
- [ ] **Step 2: Run.**
  - Run: `venv/bin/pytest strategy_engine/tests/test_noise.py -q`
  - Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.** `draw_scenarios` stores `ar1_noise(rng.standard_normal(...), ctx.ar1)` in `Scenarios.noise`. `make_context` sets `ar1`.
- [ ] **Step 4: Run.**
  - Run: `venv/bin/pytest strategy_engine/tests -q`
  - Expected: all passed.
- [ ] **Step 5: Commit.** `feat(sim): AR(1) lap noise estimated per era`

### Task 5: Backtest reporting (PIT histogram, error by stint age)

**Files:**
- Modify: `backend/strategy_engine/eval/backtest.py`, `backend/strategy_engine/tests/test_backtest.py`

**Interfaces:**
- `result["calibration"]["pit_hist"]`: a list of 10 ints. Each counts real race times whose percentile within their simulated totals falls in decile i, so the counts sum to `calibration.n`.
- `result["lap_delta_by_age"]`: a list of `{"bucket": "0-5", "n": int, "model_mae": float, "linear_mae": float, "actual_mean": float, "model_mean": float}`. The buckets are 0-5, 5-10, 10-15, 15-20, 20-30, 30-45 and 45+, over `age_delta`.

- [ ] **Step 1: Write the failing tests.**
  - In the existing `result` fixture, assert `sum(result["calibration"]["pit_hist"]) == result["calibration"]["n"]` and `len(...) == 10`.
  - Assert the `lap_delta_by_age` bucket names are exactly the list above, restricted to buckets with n > 0, and that the n values sum to `lap_delta["model"]["n"]`.
- [ ] **Step 2: Run.** `venv/bin/pytest strategy_engine/tests/test_backtest.py -q`. Expected: FAIL (KeyError).
- [ ] **Step 3: Implement.** Accumulate the percentile `(sim < actual).mean()` per calibration driver. Keep the test rows' `age_delta` alongside the predictions.
- [ ] **Step 4: Run.** The full suite. Expected: all passed.
- [ ] **Step 5: Commit.** `feat(eval): PIT histogram and lap error by stint age in backtest`

### Task 6: Refit, backtest, decide

**Files:**
- Modify: `backend/strategy_engine/artifacts/{model.json,backtest.json}` (generated)

- [ ] **Step 1: Run the fit and time it.**
  - Run: `venv/bin/python -m strategy_engine.pipeline --stage fit`
  - Expected: it completes, logs r-hat ≤ 1.05 for every hierarchy, and m, its interval and phi per era.
- [ ] **Step 2: Run the backtest.**
  - Run: `venv/bin/python -m strategy_engine.pipeline --stage backtest` in the background, logging to the scratchpad.
  - Expected: it completes in ≤ 90 min.
- [ ] **Step 3: Record the results.**
  - Compare against the Global Constraints targets G1, G2 and G3, and write each as met or missed in the ledger.
  - **If G2 < 75%:** do Task 7.
  - **If G3 regressed past its floor:** check whether management caused it by re-running the strategy metrics with `management` forced to 0. Keep whichever setting meets G3, and record a ruling.
  - **If G1 is missed:** do not tune anything. Report it.
- [ ] **Step 4: Check the Review Focus 1 and 3 sweep.**
  - Run `Engine.optimize` for every era/circuit pair.
  - Assert that every plan is legal and every number in the response is finite.
- [ ] **Step 5: Commit the artifacts.** `data: refit with Bayesian pooling, management and AR(1) noise; re-run backtest`

### Task 7 (only if G2 < 75% after Task 6): race-level pace spread

**Files:**
- Modify: `backend/strategy_engine/model/noise.py`, `backend/strategy_engine/sim/simulator.py`, `backend/strategy_engine/model/degradation.py`, `backend/strategy_engine/tests/test_noise.py`

**Interfaces:**
- `estimate_race_pace_sd(clean, fits, bps, fuel) -> float`: the sd, across driver-races, of each driver's mean clean-lap residual relative to their own driver offset in the per-race fit. This is computed from per-race residual means and needs no simulation.
- `Scenarios.pace`: shape (n, 1), drawn as `rng.standard_normal((n, 1)) · race_pace_sd` and added to every lap.
- `model["race_pace_sd"][era]` defaults to 0.

- [ ] **Step 1: Write the failing tests.**
  - `test_race_pace_shift_is_common_across_plans`: the difference between two plans is unchanged when race_pace_sd > 0.
  - `test_race_pace_sd_recovered`: on synthetic data with per-driver-race shifts of sd 0.2, the estimate is within ±0.05.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** The full suite passes.
- [ ] **Step 5: Re-run Task 6 Steps 1-3 and 5.**
- [ ] **Step 6: Commit.** `feat(sim): race-level pace spread`

### Task 8: Report, docs and UI wording

**Files:**
- Modify:
  - `frontend/src/v2/pages/ModelReport.jsx`: add a PIT histogram (10 bars, with a dashed line at the uniform level of n/10) and the age-bucket table.
  - `frontend/src/v2/pages/TireModel.jsx`: the band is labelled "80% range for the next race here", and the management sentence comes from the API.
  - `backend/strategy_engine/eval/backtest.py`: update `limitations()` text for the new findings.
  - `docs/METHODOLOGY.md`: sections 3, 4, 6 and 7.
  - `README.md`: the results table and limitations.
  - `frontend/scripts/smoke.mjs`: assert the Model Report shows "Calibration by decile".

- [ ] **Step 1: Add the smoke assertion.**
  - Run: `BASE_URL=http://localhost:3000 node frontend/scripts/smoke.mjs`, with the local API restarted on the new artifacts.
  - Expected: FAIL, because "Calibration by decile" is missing.
- [ ] **Step 2: Implement the UI.** Use recharts, consistent with `DistributionChart`, and keep the "–" fallbacks.
- [ ] **Step 3: Run the checks.**
  - `npx eslint src/v2` must be clean.
  - `smoke.mjs` must report "All screens OK".
  - The production build must compile.
- [ ] **Step 4: Update the docs.**
  - Rewrite METHODOLOGY and README from `backtest.json`. Every number must be copied from the artifact.
  - State each missed goal plainly.
- [ ] **Step 5: Commit and push.** `docs/ui: report Bayesian model, management, calibration diagnostics`
