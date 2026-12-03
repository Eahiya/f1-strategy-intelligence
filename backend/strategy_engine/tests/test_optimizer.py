from strategy_engine.sim.optimizer import enumerate_strategies, optimize
from strategy_engine.tests.conftest import tiny_model


def facts_c(facts):
    return facts["2023-2025"]["monza"]


def test_strategies_are_legal():
    _, facts = tiny_model(race_laps=53, max_stint={"SOFT": 20, "MEDIUM": 30, "HARD": 40})
    fc = facts_c(facts)
    strategies = enumerate_strategies(fc, 53)
    assert strategies
    for s in strategies:
        assert len(set(s.compounds)) >= 2
        for comp, a, b in s.stints(53):
            assert fc["min_stint"] <= b - a + 1 <= fc["max_stint"][comp]
    assert {s.stops for s in strategies} == {1, 2, 3}


def test_only_allocated_compounds_used():
    _, facts = tiny_model(allocation={"MEDIUM": "C2", "HARD": "C1"})
    strategies = enumerate_strategies(facts_c(facts), 50)
    assert strategies
    assert all("SOFT" not in s.compounds for s in strategies)


def test_high_pit_loss_low_deg_prefers_one_stop():
    model, facts = tiny_model(b1=0.02, b2=0.0, pit_loss=30.0, labels=("SOFT", "MEDIUM", "HARD"))
    best = optimize(model, facts, "2023-2025", "monza", n=300)["ranked"][0]
    assert best["stops"] == 1


def test_zero_pit_loss_prefers_more_stops():
    model, facts = tiny_model(b1=0.15, b2=0.0, labels=("SOFT", "MEDIUM", "HARD"))
    best = optimize(model, facts, "2023-2025", "monza", pit_loss_override=0.0, n=300)["ranked"][0]
    assert best["stops"] >= 2


def test_ranked_sorted_and_gap_nonnegative():
    model, facts = tiny_model(resid=0.3, sc=1.0, labels=("SOFT", "MEDIUM", "HARD"))
    res = optimize(model, facts, "2023-2025", "monza", n=300)
    means = [r["mean"] for r in res["ranked"]]
    assert means == sorted(means)
    assert all(r["gap_to_best"] >= 0 for r in res["ranked"])
    assert 0 <= res["ranked"][0]["win_prob_vs_next"] <= 1
    assert len({(r["stops"], tuple(r["compounds"])) for r in res["ranked"]}) == len(res["ranked"])
    edges = res["ranked"][0]["histogram"]["edges"]
    assert len(res["ranked"][0]["histogram"]["counts"]) == len(edges) - 1
