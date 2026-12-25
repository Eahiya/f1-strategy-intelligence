import numpy as np
import pandas as pd
import pytest

from strategy_engine.data.circuits import circuit_facts
from strategy_engine.model.degradation import fit_model
from strategy_engine.model.fuel import estimate_fuel_effect
from strategy_engine.tests.conftest import make_lap_table

NO_ALLOC = pd.DataFrame(columns=["season", "round", "circuit", "hard", "medium", "soft", "source_url"])


def fit(laps, **kw):
    return fit_model(laps, circuit_facts(laps, NO_ALLOC), n_boot=kw.pop("n_boot", 20), **kw)


def test_fuel_effect_recovered():
    laps = make_lap_table(fuel=0.06)
    assert abs(estimate_fuel_effect(laps) - 0.06) < 0.01


@pytest.mark.slow
def test_deg_params_recovered():
    m = fit(make_lap_table(n_races=8))
    p = m["circuits"]["2023-2025"]["monza"]["MEDIUM"]
    assert abs(p["b1"] - 0.05) < 0.015
    assert abs(p["b2"] - 0.25) < 0.06
    assert abs(p["breakpoint"] - 20) <= 3
    assert abs(m["fuel_s_per_lap"]["2023-2025"] - 0.06) < 0.01


@pytest.mark.slow
def test_sparse_circuit_falls_back_to_pooled():
    base = {"MEDIUM": dict(offset=0, b1=0.05, b2=0.2, breakpoint=20),
            "HARD": dict(offset=0.6, b1=0.03, b2=0.1, breakpoint=30)}
    rich = []
    for i, c in enumerate(["a", "b", "c", "d"]):
        params = dict(base, SOFT=dict(offset=-0.8, b1=0.10 + 0.01 * i, b2=0.3, breakpoint=14))
        rich.append(make_lap_table(n_races=3, seed=i, circuit=c, session_offset=100 * i, params=params,
                                   stints_override=lambda d: ((("SOFT", "HARD") if d % 3 == 0 else ("MEDIUM", "HARD")
                                                               if d % 3 == 1 else ("HARD", "MEDIUM")), 16 + d)))
    # circuit z: a single, very noisy 6-lap soft stint (one driver), the rest medium/hard
    params = dict(base, SOFT=dict(offset=-0.8, b1=0.11, b2=0.3, breakpoint=14))
    sparse = make_lap_table(n_races=1, n_drivers=4, circuit="z", session_offset=900, seed=9, noise=0.6,
                            params=params, stints_override=lambda d: (("SOFT", "HARD"), 6) if d == 0
                            else (("MEDIUM", "HARD"), 25))
    m = fit(pd.concat(rich + [sparse], ignore_index=True))
    from strategy_engine.sim.simulator import compound_params
    assert "SOFT" not in m["circuits"]["2023-2025"].get("z", {})  # one stint is too little to estimate from
    g = m["global"]["2023-2025"]["SOFT"]
    assert compound_params(m, {"allocation": None}, "2023-2025", "z", "SOFT") == g


@pytest.mark.slow
def test_exclude_session_removes_race():
    laps = make_lap_table(n_races=4)
    full = fit(laps)["circuits"]["2023-2025"]["monza"]["MEDIUM"]["n_stints"]
    excl = fit(laps, exclude_session=1000)["circuits"]["2023-2025"]["monza"]["MEDIUM"]["n_stints"]
    assert excl < full


@pytest.mark.slow
def test_bootstrap_shape():
    m = fit(make_lap_table(n_races=3), n_boot=15)
    assert len(m["bootstrap"]["2023-2025"]["monza"]["MEDIUM"]) == 15
    assert len(m["bootstrap"]["2023-2025"]["monza"]["MEDIUM"][0]) == 3


@pytest.mark.slow
def test_rare_grade_falls_back_to_its_label():
    common = make_lap_table(n_races=6)
    common["grade"] = common.compound.map({"MEDIUM": "C3", "HARD": "C2"})
    rare = make_lap_table(n_races=1, circuit="lusail", session_offset=500, seed=3)
    rare["grade"] = rare.compound.map({"MEDIUM": "C6", "HARD": "C2"})
    laps = pd.concat([common, rare], ignore_index=True)
    model = fit_model(laps, circuit_facts(laps, None), n_boot=5)
    assert "C6" not in model["global"]["2023-2025"]
    assert model["circuits"]["2023-2025"]["lusail"]["MEDIUM"]["key"] == "MEDIUM"
    assert model["circuits"]["2023-2025"]["monza"]["MEDIUM"]["key"] == "C3"
    # the fallback pools every MEDIUM stint in the era, not just the rare circuit's
    assert model["global"]["2023-2025"]["MEDIUM"]["n_stints"] == 7 * 12


def test_status_factor_averages_partially_neutralised_laps():
    from strategy_engine.model.degradation import _status_factor
    rows = [dict(session_key=1, driver="A", lap=l, lap_time=100.0, clean=True, track_status="GREEN",
                 pit_in=False, pit_out=False, pit_lane=False) for l in range(1, 11)]
    for l, t in ((11, 100.0), (12, 100.0), (13, 160.0)):  # VSC called late in lap 11; full on 13
        rows.append(dict(session_key=1, driver="A", lap=l, lap_time=t, clean=False, track_status="VSC",
                         pit_in=False, pit_out=False, pit_lane=False))
    assert abs(_status_factor(pd.DataFrame(rows), "VSC") - 1.2) < 1e-9


def test_slopes_are_within_stint_when_stint_levels_shift():
    # Second stints run 1.5 s quicker for reasons unrelated to tyres (track evolution, traffic),
    # and half the field runs MEDIUM->HARD, half HARD->MEDIUM, so no compound offset absorbs it.
    from strategy_engine.model.linear import fit_race
    params = {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.0, breakpoint=99),
              "HARD": dict(offset=0.6, b1=0.03, b2=0.0, breakpoint=99)}
    laps = make_lap_table(params=params, n_races=1, noise=0.02, fuel=0.06)
    laps.loc[laps.stint == 2, "lap_time"] -= 1.5
    clean = laps[laps.clean]
    fit = fit_race(clean, 0.06, {"MEDIUM": 99, "HARD": 99})
    assert abs(fit.params["MEDIUM"]["b1"] - 0.05) < 0.005
    assert abs(fit.params["HARD"]["b1"] - 0.03) < 0.005


@pytest.mark.slow
def test_single_short_stint_does_not_set_compound_slope():
    laps = make_lap_table(n_races=6)
    # One driver in one race bolts on softs for the last 4 laps; traffic makes them look terrible.
    sel = (laps.session_key == 1000) & (laps.driver == "D00") & (laps.lap >= 47)
    laps.loc[sel, "compound"] = "SOFT"
    laps.loc[sel, "stint"] = 3
    laps.loc[sel, "tire_age"] = laps.loc[sel, "lap"] - 46
    laps.loc[sel, "lap_time"] += 5.0 * laps.loc[sel, "tire_age"]
    model = fit_model(laps, circuit_facts(laps, None), n_boot=5)
    assert "SOFT" not in model["circuits"]["2023-2025"]["monza"]
    assert "SOFT" not in model["global"]["2023-2025"]


def _with_warmup(laps, warm):
    start = laps.groupby(["session_key", "driver", "stint"]).lap.transform("min")
    laps = laps.copy()
    laps.loc[laps.lap == start + 1, "lap_time"] += warm
    return laps


@pytest.mark.slow
def test_warmup_on_first_flying_lap_is_estimated():
    from strategy_engine.model.linear import fit_race
    from strategy_engine.model.degradation import _clean
    laps = _with_warmup(make_lap_table(n_races=1, noise=0.02), 0.4)
    fit = fit_race(_clean(laps), 0.06, {"MEDIUM": 20, "HARD": 30})
    assert abs(fit.warmup - 0.4) < 0.03
    assert abs(fit.params["MEDIUM"]["b1"] - 0.05) < 0.01
    model = fit_model(_with_warmup(make_lap_table(n_races=4, noise=0.02), 0.4),
                      circuit_facts(make_lap_table(n_races=4), None), n_boot=3)
    assert abs(model["warmup_s"]["2023-2025"] - 0.4) < 0.03


def _z_soft_laps():
    """Three circuits whose soft runs ~0.8 s quicker than the medium, varying race to race by ~0.3 s,
    and circuit z: one race where 4 drivers ran a soft stint that looks 3 s quicker."""
    rng = np.random.default_rng(11)
    mix = lambda d: ((("SOFT", "HARD") if d % 3 == 0 else ("MEDIUM", "HARD") if d % 3 == 1
                      else ("HARD", "MEDIUM")), 18 + d)
    races = []
    for i, c in enumerate(["monza", "spa", "suzuka"]):
        for r in range(3):
            params = {"SOFT": dict(offset=-0.8 + 0.3 * rng.standard_normal(), b1=0.09, b2=0.3, breakpoint=14),
                      "MEDIUM": dict(offset=0.0, b1=0.05, b2=0.25, breakpoint=20),
                      "HARD": dict(offset=0.6, b1=0.03, b2=0.15, breakpoint=30)}
            races.append(make_lap_table(n_races=1, circuit=c, session_offset=100 * i + 10 * r, seed=10 * i + r,
                                        params=params, stints_override=mix))
    z = make_lap_table(n_races=1, circuit="z", session_offset=900, seed=5, n_drivers=8,
                       stints_override=lambda d: (("SOFT", "HARD") if d < 4 else ("MEDIUM", "HARD"), 25),
                       params={"SOFT": dict(offset=-3.0, b1=0.05, b2=0.2, breakpoint=20),
                               "MEDIUM": dict(offset=0.0, b1=0.05, b2=0.25, breakpoint=20),
                               "HARD": dict(offset=0.6, b1=0.03, b2=0.15, breakpoint=30)})
    return pd.concat(races + [z], ignore_index=True)


@pytest.mark.slow
def test_noisy_single_race_circuit_now_has_its_own_shrunk_curve():
    laps = _z_soft_laps()
    m = fit_model(laps, circuit_facts(laps, None), n_boot=3)
    soft = m["circuits"]["2023-2025"]["z"]["SOFT"]
    pool = m["global"]["2023-2025"]["SOFT"]["offset"]
    assert -3.0 < soft["offset"] < pool  # its own curve, pulled toward the era's soft
    assert soft["weight_local"] <= 1.0
    assert "MEDIUM" in m["circuits"]["2023-2025"]["monza"]


@pytest.mark.slow
def test_fold_without_circuits_only_race_falls_back():
    from strategy_engine.sim.simulator import compound_params
    laps = _z_soft_laps()
    facts = circuit_facts(laps, None)
    m = fit_model(laps, facts, exclude_session=1900, n_boot=3)
    assert "SOFT" not in m["circuits"]["2023-2025"].get("z", {})
    p = compound_params(m, facts["2023-2025"]["z"], "2023-2025", "z", "SOFT")
    assert p is not None and all(np.isfinite(p[k]) for k in ("offset", "b1", "b2"))


@pytest.mark.slow
def test_bootstrap_rows_are_predictive_draws():
    m = fit(make_lap_table(n_races=6), n_boot=25)
    rows = np.asarray(m["bootstrap"]["2023-2025"]["monza"]["MEDIUM"])
    assert rows.shape == (25, 3) and np.all(np.isfinite(rows))
    assert rows[:, 1].std() > 0
    assert m["hierarchy"]["2023-2025"]["b1"]["rhat_max"] <= 1.05


def _one_compound_per_driver(laps):
    """Every driver runs the whole race on one set, half on MEDIUM and half on HARD (as OpenF1 records
    2024 Monaco, where the tyre changes under the lap-1 red flag are missing)."""
    laps = laps.copy()
    drivers = sorted(laps.driver.unique())
    hard = laps.driver.isin(drivers[1::2])
    laps["compound"] = np.where(hard, "HARD", "MEDIUM")
    laps["stint"] = 1
    laps["tire_age"] = laps.lap
    laps.loc[hard, "lap_time"] += 3.0  # slower drivers happen to be on HARD: pace, not tyres
    return laps


def test_compound_offset_is_not_reported_when_no_driver_ran_two_compounds():
    from strategy_engine.model.linear import fit_race
    params = {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.0, breakpoint=99),
              "HARD": dict(offset=0.6, b1=0.03, b2=0.0, breakpoint=99)}
    laps = _one_compound_per_driver(make_lap_table(params=params, n_races=1, noise=0.02, fuel=0.06))
    fit = fit_race(laps[laps.clean], 0.06, {"MEDIUM": 99, "HARD": 99})
    assert fit.params["HARD"]["offset_valid"] is False
    assert fit.params["MEDIUM"]["offset_valid"] is True


@pytest.mark.slow
def test_unidentified_race_offset_does_not_reach_the_circuit_curve():
    laps = make_lap_table(n_races=6)
    bad = _one_compound_per_driver(laps[laps.session_key == laps.session_key.min()])
    laps = pd.concat([laps[laps.session_key != laps.session_key.min()], bad], ignore_index=True)
    model = fit(laps, n_boot=5)
    hard = model["circuits"]["2023-2025"]["monza"]["HARD"]
    truth = fit(make_lap_table(n_races=6), n_boot=5)["circuits"]["2023-2025"]["monza"]["HARD"]
    assert abs(hard["offset"] - truth["offset"]) < 0.3


@pytest.mark.slow
def test_unidentified_race_offset_does_not_reach_the_bootstrap_draws():
    from strategy_engine.model.degradation import PARAMS
    laps = make_lap_table(n_races=6)
    bad = _one_compound_per_driver(laps[laps.session_key == laps.session_key.min()])
    # A second circuit with a different HARD offset, so circuits really differ and the local
    # estimate gets weight (one circuit alone gets none, which would hide the leak).
    spa = make_lap_table(n_races=6, circuit="spa", session_offset=500, seed=3,
                         params={"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.25, breakpoint=20),
                                 "HARD": dict(offset=1.6, b1=0.03, b2=0.15, breakpoint=30)})
    laps = pd.concat([laps[laps.session_key != laps.session_key.min()], bad, spa], ignore_index=True)
    model = fit(laps, n_boot=40)
    hard = model["circuits"]["2023-2025"]["monza"]["HARD"]
    i = PARAMS.index("offset")
    draws = [d[i] for d in model["bootstrap"]["2023-2025"]["monza"]["HARD"]]
    assert max(abs(x - hard["offset"]) for x in draws) < 1.0


@pytest.mark.slow
def test_held_out_race_does_not_reach_management_or_lap_noise():
    """As in the backtest: one shared cache, the held-out race excluded. Scrambling that race's laps must not move
    the tyre-management estimate or the lap-noise persistence used to predict it."""
    laps = make_lap_table(n_races=6, noise=0.3)
    held = int(laps.session_key.iloc[0])
    cache = {}
    a = fit(laps, exclude_session=held, cache=cache)
    rng = np.random.default_rng(1)
    scrambled = laps.copy()
    rows = scrambled.session_key == held
    scrambled.loc[rows, "lap_time"] += np.cumsum(rng.standard_normal(rows.sum())) + 0.5 * scrambled.loc[rows, "tire_age"]
    b = fit(scrambled, exclude_session=held, cache=cache)
    assert a["management"] == b["management"]
    assert a["noise_ar1"] == b["noise_ar1"]


@pytest.mark.slow
def test_tyres_never_get_faster_with_age_in_any_draw():
    """A tyre that barely wears, measured noisily, must not be drawn as one that gets quicker as it ages:
    every draw and every curve keeps wear at or above zero, before and after the cliff."""
    params = {"MEDIUM": dict(offset=0.0, b1=0.004, b2=0.0, breakpoint=40),
              "HARD": dict(offset=0.6, b1=0.002, b2=0.0, breakpoint=45)}
    m = fit(make_lap_table(params=params, n_races=3, noise=0.6, seed=3), n_boot=200)
    for label in ("MEDIUM", "HARD"):
        rows = np.asarray(m["bootstrap"]["2023-2025"]["monza"][label])
        assert rows[:, 1].min() >= 0, label
        assert (rows[:, 1] + rows[:, 2]).min() >= -1e-9, label
        curve = m["circuits"]["2023-2025"]["monza"][label]
        assert curve["b1"] >= 0 and curve["b1"] + curve["b2"] >= -1e-9
    for g in m["global"]["2023-2025"].values():
        assert g["b1"] >= 0 and g["b1"] + g["b2"] >= -1e-9
