import pandas as pd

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


def test_deg_params_recovered():
    m = fit(make_lap_table(n_races=8))
    p = m["circuits"]["2023-2025"]["monza"]["MEDIUM"]
    assert abs(p["b1"] - 0.05) < 0.015
    assert abs(p["b2"] - 0.25) < 0.06
    assert abs(p["breakpoint"] - 20) <= 3
    assert abs(m["fuel_s_per_lap"]["2023-2025"] - 0.06) < 0.01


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
    z = m["circuits"]["2023-2025"]["z"]["SOFT"]
    g = m["global"]["2023-2025"]["SOFT"]
    assert z["n_stints"] == 1
    assert z["weight_local"] < 0.3
    assert abs(z["b1"] - g["b1"]) < 0.05


def test_exclude_session_removes_race():
    laps = make_lap_table(n_races=4)
    full = fit(laps)["circuits"]["2023-2025"]["monza"]["MEDIUM"]["n_stints"]
    excl = fit(laps, exclude_session=1000)["circuits"]["2023-2025"]["monza"]["MEDIUM"]["n_stints"]
    assert excl < full


def test_bootstrap_shape():
    m = fit(make_lap_table(n_races=3), n_boot=15)
    assert len(m["bootstrap"]["2023-2025"]["monza"]["MEDIUM"]) == 15
    assert len(m["bootstrap"]["2023-2025"]["monza"]["MEDIUM"][0]) == 3
