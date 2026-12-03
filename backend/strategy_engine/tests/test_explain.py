import re

from strategy_engine.sim.optimizer import optimize
from strategy_engine.tests.conftest import tiny_model


def formatted_facts(facts):
    out = set()
    for v in facts.values():
        if isinstance(v, (int, float)):
            for fmt in ("{:.0f}", "{:.1f}", "{:.2f}", "{:.3f}", "{:.0%}"):
                out.add(fmt.format(v).rstrip("%"))
    return out


def test_explanation_numbers_match_result():
    model, facts = tiny_model(resid=0.3, sc=1.2, labels=("SOFT", "MEDIUM", "HARD"))
    res = optimize(model, facts, "2023-2025", "monza", n=300)
    text, f = res["explanation"], res["explanation_facts"]
    allowed = formatted_facts(f)
    for num in re.findall(r"\d+(?:\.\d+)?", re.sub(r"\b\d-stop\b|\b[SMH](?:-[SMH])+\b", "", text)):
        assert num in allowed, (num, text)
    assert f["best_stops"] == res["ranked"][0]["stops"]
    assert f"lap {facts['2023-2025']['monza']['race_laps']}" not in text
