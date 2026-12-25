"""The tyre cliff is kept only where it predicts held-out races better than steady wear."""
import pytest

from strategy_engine.model.degradation import _clean, choose_cliffs, search_breakpoints
from strategy_engine.model.fuel import estimate_fuel_effect
from strategy_engine.tests.conftest import make_lap_table

pytestmark = pytest.mark.slow   # fits every race several times

LINEAR = {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.0, breakpoint=20),
          "HARD": dict(offset=0.6, b1=0.03, b2=0.0, breakpoint=30)}
CLIFF = {"MEDIUM": dict(offset=0.0, b1=0.05, b2=0.25, breakpoint=20),
         "HARD": dict(offset=0.6, b1=0.03, b2=0.15, breakpoint=30)}


def cliffs(params, noise=0.3):
    clean = _clean(make_lap_table(params=params, n_races=10, noise=noise, seed=3))
    fuel = estimate_fuel_effect(clean)
    bps = search_breakpoints(clean, fuel)
    return bps, choose_cliffs(clean, fuel, bps)


def test_steady_wear_loses_the_cliff_the_search_found():
    found, (kept, report) = cliffs(LINEAR)
    assert set(found) == {"MEDIUM", "HARD"}          # in-sample, a cliff always fits a little better
    assert kept == {}
    assert {r["key"] for r in report} == {"MEDIUM", "HARD"}
    assert all(not r["kept"] for r in report)


def test_a_real_cliff_is_kept_at_its_lap():
    _, (kept, report) = cliffs(CLIFF, noise=0.15)
    assert abs(kept["MEDIUM"] - 20) <= 3
    assert all(r["kept"] for r in report if r["key"] == "MEDIUM")
