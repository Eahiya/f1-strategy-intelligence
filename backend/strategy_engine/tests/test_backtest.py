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
