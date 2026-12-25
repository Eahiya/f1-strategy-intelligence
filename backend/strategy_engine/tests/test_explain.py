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


def _facts(**kw):
    f = {"best_stops": 1, "best_label": "S-M", "longest_compound": "MEDIUM", "stint_laps": 34, "deg_loss": 8.6,
         "b1": 0.02, "breakpoint": 8, "pit_loss": 30.6, "pit_loss_sc": 27.7, "sc_per_race": 1.2,
         "gap_next": 6.0, "win_prob": 0.7, "next_label": "M-H", "next_stops": 1,
         "alt_stops": 2, "alt_label": "M-S-S", "alt_gap": 18.4}
    f.update(kw)
    return {"explanation_facts": f}


def test_explanation_calls_a_near_tie_a_tie():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(gap_next=0.002, win_prob=0.43, next_label="M-S"))
    assert "0.0 s ahead" not in text and "43%" not in text
    assert "M-S" in text and "too close to separate" in text


def test_explanation_wording_for_no_safety_cars_and_early_warmup():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(sc_per_race=0.0, b1=-0.014))
    assert "0.0 safety cars" not in text and "no safety cars" in text
    assert "-0.014" not in text and "hardly wears for the first 8 laps" in text


def test_explanation_says_the_user_chose_no_safety_cars():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(sc_per_race=0.0, sc_measured=False))
    assert "races measured here" not in text and "no safety cars assumed" in text
    text = explain(_facts(sc_per_race=2.0, sc_measured=False))
    assert "2.0 safety cars per race (your setting)" in text


def test_optimize_reports_whether_safety_cars_are_measured():
    model, facts = tiny_model(resid=0.3, sc=1.2, labels=("SOFT", "MEDIUM", "HARD"))
    assert optimize(model, facts, "2023-2025", "monza", n=100)["explanation_facts"]["sc_measured"] is True
    over = optimize(model, facts, "2023-2025", "monza", sc_override=0.0, n=100)
    assert over["explanation_facts"]["sc_measured"] is False


def test_explanation_wear_wording_follows_the_sign_of_the_second_slope():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(b1=0.05, b2=-0.03))
    assert "rising faster" not in text and "levelling off after 8 laps" in text
    assert "rising faster after 8 laps" in explain(_facts(b1=0.05, b2=0.04))


def test_explanation_names_a_mirror_plan_as_either_order():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(gap_next=0.02, win_prob=0.43, next_label="M-S", mirror=True))
    assert "either order" in text and "M-S" in text
    assert "too close to separate" not in text and "43%" not in text


def test_explanation_facts_flag_a_mirror_plan():
    from strategy_engine.sim.explain import explanation_facts
    base = {"inputs": {"deg": {"SOFT": {"b1": 0.05, "b2": 0.0, "breakpoint": 8}, "MEDIUM": {"b1": 0.03, "b2": 0.0, "breakpoint": 8}},
                       "pit_loss_s": 22.0, "pit_loss_sc_s": 12.0, "sc_per_race": 1.0}, "race_laps": 50}
    plan = lambda c, laps, gap: {"compounds": c, "pit_laps": laps, "stops": len(laps), "label": "-".join(x[0] for x in c),
                                 "gap_to_best": gap, "win_prob_vs_next": 0.43}
    mirrored = explanation_facts({**base, "ranked": [plan(["SOFT", "MEDIUM"], [20], 0.0), plan(["MEDIUM", "SOFT"], [30], 0.02)]})
    other = explanation_facts({**base, "ranked": [plan(["SOFT", "MEDIUM"], [20], 0.0), plan(["SOFT", "MEDIUM"], [22], 0.02)]})
    assert mirrored["mirror"] is True and other["mirror"] is False


def test_explanation_of_steady_wear_names_no_cliff():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(b1=0.045, b2=0.0))
    assert "0.045 s per lap, steadily" in text and "after 8 laps" not in text


def test_explanation_gives_both_safety_car_stop_costs_when_they_differ():
    from strategy_engine.sim.explain import explain
    text = explain(_facts(pit_loss=21.5, pit_loss_sc=18.1, pit_loss_sc_later=14.3))
    assert "18.1 s as a safety car comes out and 14.3 s once the field is behind it" in text
    assert "or 27.7 s under a safety car" in explain(_facts())     # older results without the later cost
