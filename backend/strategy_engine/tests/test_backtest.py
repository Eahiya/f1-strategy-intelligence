import numpy as np
import pandas as pd
import pytest

from strategy_engine.data.circuits import circuit_facts
from strategy_engine.eval import backtest
from strategy_engine.tests.conftest import make_lap_table

NO_ALLOC = pd.DataFrame(columns=["season", "round", "circuit", "hard", "medium", "soft", "source_url"])
PARAMS = {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.3, breakpoint=18),
          "HARD": dict(offset=0.6, b1=0.03, b2=0.2, breakpoint=26)}


@pytest.fixture(scope="module")
def result():
    laps = pd.concat([make_lap_table(PARAMS, n_races=3, seed=i, circuit=c, session_offset=100 * i, noise=0.15)
                      for i, c in enumerate(["a", "b", "c"])], ignore_index=True)
    facts = circuit_facts(laps, NO_ALLOC)
    calls = []
    real = backtest.fit_model

    def spy(*a, **kw):
        calls.append(kw.get("exclude_session"))
        return real(*a, **kw)

    backtest.fit_model = spy
    try:
        res = backtest.run_backtest(laps, facts, n_boot=10, n_sims=200, lgbm_trees=60)
    finally:
        backtest.fit_model = real
    return laps, res, calls


def test_model_beats_baselines_on_synthetic(result):
    _, res, _ = result
    ld = res["lap_delta"]
    assert ld["model"]["mae"] < ld["baseline_mean"]["mae"]
    assert ld["model"]["mae"] < ld["baseline_linear"]["mae"]
    assert "lgbm" in ld and ld["lgbm"]["mae"] > 0


def test_no_leakage_target_race_excluded(result):
    laps, res, calls = result
    evaluated = {r["session_key"] for r in res["per_race"]}
    assert evaluated == set(laps.session_key.unique())
    assert evaluated <= set(calls)


def test_stop_count_confusion_sums_to_n(result):
    _, res, _ = result
    sc = res["stop_count"]
    assert sum(map(sum, sc["confusion"])) == len(res["per_race"])
    assert 0 <= sc["accuracy"] <= 1
    assert res["pit_window"]["mae_laps"] >= 0
    assert 0 <= res["calibration"]["inside_p10_p90"] <= 1
    first = res["per_race"][0]
    assert {"recommended", "actual_top10", "lap_mae", "stop_match"} <= set(first)


def test_model_prediction_accounts_for_warmup_anchor():
    import pandas as pd
    from strategy_engine.eval.backtest import _model_pred
    from strategy_engine.tests.conftest import tiny_model
    model, facts = tiny_model(b1=0.05, b2=0.0, bp=99)
    model["warmup_s"] = {"2023-2025": 0.3}
    rows = pd.DataFrame({"era": ["2023-2025"] * 2, "circuit": ["monza"] * 2, "compound": ["MEDIUM"] * 2,
                         "tire_age": [11, 11], "age_first": [1, 1], "anchor_warm": [True, False]})
    assert list(_model_pred(rows, model, facts).round(6)) == [0.2, 0.5]


def test_limitations_report_lost_baselines_and_undercoverage():
    from strategy_engine.eval.backtest import limitations
    r = {"excluded": [], "per_race": [],
         "lap_delta": {"model": {"mae": 1.04}, "baseline_mean": {"mae": 1.07}, "baseline_linear": {"mae": 1.02},
                       "lgbm": {"mae": 0.95}},
         "calibration": {"inside_p10_p90": 0.66, "n": 533}}
    text = " ".join(limitations(r))
    assert "linear baseline" in text and "1.020" in text
    assert "66%" in text and "80%" in text


def test_limitations_report_overwide_range_and_long_stint_bias():
    from strategy_engine.eval.backtest import limitations
    r = {"excluded": [], "per_race": [],
         "lap_delta": {"model": {"mae": 1.03}, "baseline_mean": {"mae": 1.07}, "baseline_linear": {"mae": 1.02},
                       "lgbm": {"mae": 0.95}},
         "lap_delta_by_age": [{"bucket": "0-5", "n": 5000, "actual_mean": 0.0, "model_mean": 0.0},
                              {"bucket": "20-30", "n": 5000, "actual_mean": 0.64, "model_mean": 1.09},
                              {"bucket": "45+", "n": 800, "actual_mean": -0.06, "model_mean": 2.47}],
         "calibration": {"inside_p10_p90": 0.8518, "n": 533, "pit_hist": [19, 37, 27, 78, 72, 58, 42, 68, 72, 60]}}
    text = " ".join(limitations(r))
    assert "slightly too wide" in text and "85%" in text
    assert "slower than the simulated median" in text      # 300 of 533 above the median
    assert "20-30" in text and "1.09" in text and "0.64" in text
    assert "45+" not in text          # too few laps to quote


def _race(rows, R=6):
    """rows: driver -> (finish_pos, [(lap, stint, compound), ...])"""
    recs = [{"driver": d, "team": "T", "finish_pos": pos, "race_laps": R, "lap": lap, "stint": st,
             "compound": c, "lap_time": 90.0} for d, (pos, laps) in rows.items() for lap, st, c in laps]
    return pd.DataFrame(recs)


def test_actual_strategies_merges_unlabelled_final_lap_into_last_stint():
    # OpenF1 often logs the winner's last lap with no stint (stint 0, UNKNOWN).
    laps = [(1, 1, "MEDIUM"), (2, 1, "MEDIUM"), (3, 2, "HARD"), (4, 2, "HARD"), (5, 2, "HARD"), (6, 0, "UNKNOWN")]
    a = backtest._actual_strategies(_race({"ANT": (1, laps)}))[0]
    assert [s["compound"] for s in a["stints"]] == ["MEDIUM", "HARD"]
    assert a["stints"][-1] == {"compound": "HARD", "laps": 4, "first": 3, "last": 6}


def test_actual_strategies_keeps_top_ten_whose_final_lap_is_missing():
    # Non-winners routinely lack the final lap in OpenF1; they are still top-ten strategies.
    full = [(l, 1 if l <= 3 else 2, "MEDIUM" if l <= 3 else "HARD") for l in range(1, 7)]
    short = full[:-1]
    out = backtest._actual_strategies(_race({"ANT": (1, full), "RUS": (2, short), "XXX": (11, full)}))
    assert [a["driver"] for a in out] == ["ANT", "RUS"]
    assert out[0]["race_time"] == 540.0
    assert out[1]["race_time"] is None  # incomplete laps cannot be compared with a full race time


AGE_BUCKETS = ["0-5", "5-10", "10-15", "15-20", "20-30", "30-45", "45+"]


def test_calibration_histogram_counts_every_driver(result):
    _, res, _ = result
    cal = res["calibration"]
    assert len(cal["pit_hist"]) == 10 and sum(cal["pit_hist"]) == cal["n"]


def test_lap_error_by_stint_age(result):
    _, res, _ = result
    rows = res["lap_delta_by_age"]
    names = [r["bucket"] for r in rows]
    assert names == [b for b in AGE_BUCKETS if b in names]
    assert sum(r["n"] for r in rows) == res["lap_delta"]["model"]["n"]
    assert all({"model_mae", "linear_mae", "actual_mean", "model_mean"} <= set(r) for r in rows)


def _close(a, b, tol):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k], tol) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(_close(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        return abs(a - b) <= tol
    return a == b


def _same_or_tied(a, b):
    from strategy_engine.sim.explain import TIE_S
    same = {k: v for k, v in a.items() if k != "mean"} == {k: v for k, v in b.items() if k != "mean"}
    return abs(a["mean"] - b["mean"]) < (1.0 if same else TIE_S)


def test_same_or_tied_accepts_float_noise_and_ties_but_not_a_different_plan():
    mh = {"label": "M-H", "compounds": ["MEDIUM", "HARD"], "pit_laps": [21], "stops": 1}
    hm = {"label": "H-M", "compounds": ["HARD", "MEDIUM"], "pit_laps": [29], "stops": 1}
    assert _same_or_tied({**mh, "mean": 4170.882}, {**mh, "mean": 4171.238})
    assert _same_or_tied({**mh, "mean": 4169.495}, {**hm, "mean": 4169.632})
    assert not _same_or_tied({**mh, "mean": 4169.495}, {**hm, "mean": 4171.0})
    assert not _same_or_tied({**mh, "mean": 4169.0}, {**mh, "mean": 4171.0})


def test_close_tolerates_last_digit_float_noise_only():
    assert _close({"m": {"mae": 0.1768, "n": 2160}}, {"m": {"mae": 0.1769, "n": 2160}}, tol=1e-3)
    assert not _close({"m": {"mae": 0.1768, "n": 2160}}, {"m": {"mae": 0.19, "n": 2160}}, tol=1e-3)
    assert not _close({"m": {"mae": 0.1768, "n": 2160}}, {"m": {"mae": 0.1768, "n": 2159}}, tol=1e-3)
    assert _close([4170.882, 5000.0], [4171.238, 5000.0], tol=1.0)
    assert not _close([4170.882], [4173.0], tol=1.0) and not _close([1.0], [1.0, 2.0], tol=1.0)


@pytest.mark.slow
def test_parallel_folds_match_sequential():
    laps = pd.concat([make_lap_table(PARAMS, n_races=2, seed=i, circuit=c, session_offset=100 * i, noise=0.15)
                      for i, c in enumerate(["a", "b"])], ignore_index=True)
    facts = circuit_facts(laps, NO_ALLOC)
    kw = dict(n_boot=10, n_sims=100, lgbm_trees=30)
    one = backtest.run_backtest(laps, facts, workers=1, **kw)
    two = backtest.run_backtest(laps, facts, workers=2, **kw)
    # Workers run XLA and BLAS single-threaded while the sequential run is multi-threaded, so reductions add floats
    # in a different order and the fit differs in the last digits. Seeds are the same, so the chosen plans must
    # match exactly; the figures computed from the fit may differ slightly (seen in CI: MAE 0.1768 against 0.1769,
    # and a plan's mean race time 4170.88 s against 4171.24 s).
    assert _close(one["lap_delta"], two["lap_delta"], tol=1e-3), (one["lap_delta"], two["lap_delta"])
    # Near-tied plans (often the same tyres in reverse order) can swap places on that noise, so each race must get
    # the same plan, or two plans the optimiser itself would call a tie (seen in CI: M-H at 4169.50 s against H-M
    # at 4169.63 s).
    picks = lambda res: [r["recommended"] for r in res["per_race"]]
    assert len(picks(one)) == len(picks(two))
    for a, b in zip(picks(one), picks(two)):
        assert _same_or_tied(a, b), (a, b)
    assert one["calibration"] == two["calibration"]


def test_single_race_circuit_noise_level_is_not_taken_from_the_held_out_race():
    """The held-out race's residual spread would set the width of its own calibration range."""
    from strategy_engine.eval.backtest import _fill_single_race_circuit
    model = {"base_lap": {"2026": {"a": 90.0}}, "residual_sd": {"2026": {"a": 0.6, "b": 0.8}}}
    full = {"base_lap": {"2026": {"a": 90.0, "lone": 80.0}}, "residual_sd": {"2026": {"a": 0.6, "b": 0.8, "lone": 3.0}}}
    _fill_single_race_circuit(model, full, "2026", "lone")
    assert model["residual_sd"]["2026"]["lone"] == pytest.approx(np.sqrt((0.6 ** 2 + 0.8 ** 2) / 2), abs=1e-4)


def test_neutralised_periods_follow_the_field_not_one_driver():
    from strategy_engine.eval.backtest import neutralised_periods
    status = {**{lap: "GREEN" for lap in range(1, 21)}, 5: "SC", 6: "SC", 7: "SC", 12: "VSC", 13: "VSC", 18: "RED"}
    rows = [dict(driver=d, lap=lap, track_status=s) for d in "ABCD" for lap, s in status.items()]
    rows.append(dict(driver="A", lap=15, track_status="SC"))       # one driver's stray flag on lap 15
    rows = [r for r in rows if not (r["driver"] == "A" and r["lap"] == 15 and r["track_status"] == "GREEN")]
    assert neutralised_periods(pd.DataFrame(rows)) == [
        {"kind": "SC", "first": 5, "last": 7}, {"kind": "VSC", "first": 12, "last": 13},
        {"kind": "RED", "first": 18, "last": 18}]


def test_neutralised_periods_empty_for_a_green_race():
    from strategy_engine.eval.backtest import neutralised_periods
    rows = pd.DataFrame([dict(driver=d, lap=lap, track_status="GREEN") for d in "AB" for lap in range(1, 6)])
    assert neutralised_periods(rows) == []


def test_backtest_reports_the_held_out_undercut_check(result):
    _, res, _ = result
    uc = res["undercut_check"]
    assert uc["n"] >= 0 and uc["held_out"] is True


def test_pre_race_pace_inputs_use_only_earlier_rounds():
    laps = make_lap_table(PARAMS, n_races=5, noise=0.15)
    full = backtest.fit_model(laps, circuit_facts(laps, NO_ALLOC), n_boot=5)
    attempts, pace = backtest._undercut_inputs(laps, full)
    rounds = laps.drop_duplicates("session_key").set_index("session_key")["round"]
    assert pace and all(rounds[sk] >= 4 for sk, _ in pace)
    assert isinstance(attempts, dict)
