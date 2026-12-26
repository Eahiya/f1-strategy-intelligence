import numpy as np
import pandas as pd
import pytest

from strategy_engine.model.passing import close_pairs, fit_passing, needed_advantage, undercut_attempts


def race(times: dict, R=None, circuit="monza", sk=1, pits=None, status=None, compound="MEDIUM"):
    """A lap table from {driver: [lap times]}; pits: {driver: in-lap}; status: {lap: track status}."""
    pits, status = pits or {}, status or {}
    R = R or max(len(t) for t in times.values())
    rows = []
    for pos, (d, t) in enumerate(times.items(), 1):
        for i, x in enumerate(t, 1):
            stopped = d in pits and i > pits[d]
            rows.append(dict(season=2024, round=sk, era="2023-2025", circuit=circuit, session_key=sk,
                             circuit_name=circuit, country="", driver=d, team=f"T{d}", lap=i, lap_time=x,
                             compound="HARD" if stopped else compound, grade=None, stint=2 if stopped else 1,
                             tire_age=(i - pits[d] - 1) if stopped else i, pit_in=pits.get(d) == i,
                             pit_lane=False, pit_out=d in pits and i == pits[d] + 1,
                             track_status=status.get(i, "GREEN"), rainfall=False, track_temp=30.0,
                             race_laps=R, finish_pos=pos, drop_reason=None, clean=True))
    return pd.DataFrame(rows)


def test_close_pairs_finds_the_car_within_a_second_and_whether_it_got_by():
    # B starts 0.5 s behind A and is 0.7 s/lap quicker from lap 3: past on lap 3.
    a = [90.0] * 6
    b = [90.5, 90.0, 89.3, 90.0, 90.0, 90.0]
    p = close_pairs(race({"A": a, "B": b}), advantage=lambda leader, follower, lap: 0.7)
    lap2 = p[p.lap == 2].iloc[0]
    assert lap2.follower == "B" and lap2.gap == pytest.approx(0.5) and lap2.passed
    assert not p[p.lap == 1].iloc[0].passed


def test_close_pairs_skips_pit_laps_and_neutralised_laps():
    a, b = [90.0] * 8, [90.4] + [90.0] * 7
    pairs = close_pairs(race({"A": a, "B": b}, pits={"A": 4}, status={6: "SC"}), advantage=lambda *x: 0.0)
    # A's in-lap 4 and out-lap 5 are out, and so is the lap into the safety car
    assert not set(pairs.lap) & {3, 4, 5, 6}


def synthetic_events(n=6000, seed=0):
    rng = np.random.default_rng(seed)
    circuit = rng.choice(["monaco", "sakhir"], n)
    adv = rng.normal(0.3, 0.5, n)
    gap = rng.uniform(0, 1, n)
    a = np.where(circuit == "monaco", -4.0, -1.5)
    p = 1 / (1 + np.exp(-(a + 2.5 * adv - 1.0 * gap)))
    return pd.DataFrame(dict(circuit=circuit, era="2023-2025", session_key=rng.integers(0, 60, n), advantage=adv,
                             gap=gap, passed=rng.random(n) < p))


def test_fit_passing_recovers_harder_passing_at_one_circuit():
    fit = fit_passing(synthetic_events())
    assert fit["slope"] == pytest.approx(2.5, abs=0.5)
    m, s = fit["circuits"]["2023-2025"]["monaco"], fit["circuits"]["2023-2025"]["sakhir"]
    assert m["intercept"] < s["intercept"] - 1.5
    assert needed_advantage(fit, "2023-2025", "monaco") > needed_advantage(fit, "2023-2025", "sakhir") + 0.5


def test_a_circuit_with_few_close_laps_borrows_from_the_rest():
    ev = synthetic_events()
    few = ev[ev.circuit == "monaco"].head(15).assign(circuit="newtrack")
    ev = pd.concat([ev, few])
    pooled = fit_passing(ev)["circuits"]["2023-2025"]["newtrack"]["intercept"]
    alone = fit_passing(ev, circuit_sd=100.0)["circuits"]["2023-2025"]["newtrack"]["intercept"]
    era = fit_passing(ev)["intercept"]["2023-2025"]
    assert alone < pooled < era                     # 15 close laps: pulled towards the era's average
    assert pooled - alone > 0.5


def test_undercut_attempts_reads_who_came_out_ahead():
    # B runs 1.5 s behind A, pits on lap 10; A covers on lap 11. B's new tyres make up the gap.
    R = 25
    a = [90.0] * R
    b = [91.5] + [90.0] * (R - 1)
    a[10], b[9] = 110.0, 110.0                      # in-laps (lap 11 for A, lap 10 for B)
    b[10], b[11] = 88.0, 88.5                       # quick out-lap and next lap on new tyres
    att = undercut_attempts(race({"A": a, "B": b}, pits={"A": 11, "B": 10}))
    assert len(att) == 1
    r = att.iloc[0]
    assert (r.attacker, r.defender, r.attacker_pit, r.defender_pit) == ("B", "A", 10, 11)
    assert r.gap == pytest.approx(1.5)
    assert r.attacker_ahead == (sum(b[:12]) < sum(a[:12]))
    assert r.gap_after == pytest.approx(sum(b[:12]) - sum(a[:12]))


def test_undercut_check_scores_the_model_against_simple_rules():
    from strategy_engine.model.passing import undercut_check
    from strategy_engine.tests.conftest import tiny_model
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    base = dict(session_key=1, season=2024, round=1, circuit="monza", era="2023-2025", attacker="B", defender="A",
                lap=20, attacker_pit=20, attacker_compound="MEDIUM", attacker_age=19, attacker_next="HARD",
                defender_compound="MEDIUM", defender_age=19, defender_next="HARD")
    att = pd.DataFrame([{**base, "gap": 0.5, "defender_pit": 23, "attacker_ahead": True},
                        {**base, "gap": 9.0, "defender_pit": 21, "attacker_ahead": False},
                        {**base, "gap": 8.5, "defender_pit": 21, "attacker_ahead": False},
                        {**base, "gap": 0.4, "defender_pit": 22, "attacker_ahead": True}])
    r = undercut_check(att, model, facts)
    assert r["n"] == 4 and r["model"]["accuracy"] == 1.0
    assert r["pit_first"]["accuracy"] == 0.5 and r["ahead_keeps"]["accuracy"] == 0.5
    assert r["model"]["brier"] < r["base_rate"]["brier"]
    assert [b["n"] for b in r["by_cover"]] == [2, 1, 1]


def test_undercut_predictions_use_each_cars_pre_race_pace_when_known():
    from strategy_engine.model.passing import predict_undercuts, score_undercuts
    from strategy_engine.tests.conftest import tiny_model
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    base = dict(session_key=1, season=2024, round=5, circuit="monza", era="2023-2025", attacker="B", defender="A",
                lap=20, attacker_pit=20, attacker_compound="MEDIUM", attacker_age=19, attacker_next="HARD",
                defender_compound="MEDIUM", defender_age=19, defender_next="HARD", gap=3.0, defender_pit=21,
                attacker_ahead=True)
    att = pd.DataFrame([base])
    plain = predict_undercuts(att, model, facts)
    quick = predict_undercuts(att, model, facts, pace={(1, "B"): -0.8, (1, "A"): 0.0})
    assert quick.p.iloc[0] > plain.p.iloc[0] + 0.2
    assert not plain.pace_known.iloc[0] and quick.pace_known.iloc[0]
    s = score_undercuts(pd.concat([plain, quick]))
    assert s["n"] == 2 and s["with_pace"] == 1


def _swings(n_races=40, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for sk in range(n_races):
        for _ in range(4):
            cover = int(rng.integers(1, 4))
            res = 2.0 - 1.2 * cover + rng.normal(0, 1.0)
            if rng.random() < 0.1:
                res += rng.choice([-40.0, 40.0])                 # a slow stop or a spin
            rows.append(dict(session_key=sk, cover=cover, residual=res))
    return pd.DataFrame(rows)


def test_undercut_correction_is_a_robust_line_in_the_cover_laps():
    from strategy_engine.model.passing import fit_undercut_correction
    c = fit_undercut_correction(_swings())
    assert c["at_stop_s"] == pytest.approx(2.0, abs=0.5) and c["per_lap_s"] == pytest.approx(-1.2, abs=0.25)
    assert c["n"] == 160


def test_undercut_correction_leaves_a_race_out_and_needs_enough_attempts():
    from strategy_engine.model.passing import fit_undercut_correction
    sw = _swings()
    sw.loc[sw.session_key == 0, "residual"] = 500.0
    assert fit_undercut_correction(sw, exclude_session=0)["n"] == 156
    none = fit_undercut_correction(sw.head(10))
    assert none == {"at_stop_s": 0.0, "per_lap_s": 0.0, "n": 10}


def test_undercut_swings_are_the_real_gap_change_less_the_predicted_one():
    from strategy_engine.model.passing import undercut_swings
    from strategy_engine.tests.conftest import tiny_model
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    base = dict(session_key=1, season=2024, round=1, circuit="monza", era="2023-2025", attacker="B", defender="A",
                lap=20, attacker_pit=20, attacker_compound="MEDIUM", attacker_age=19, attacker_next="HARD",
                defender_compound="MEDIUM", defender_age=19, defender_next="HARD", gap=1.0, defender_pit=21,
                attacker_ahead=True)
    sw = undercut_swings(pd.DataFrame([{**base, "gap_after": -2.0}, {**base, "gap_after": 1.0}]), model, facts)
    assert list(sw.cover) == [1, 1]
    assert sw.residual.iloc[0] - sw.residual.iloc[1] == pytest.approx(-3.0)
    assert sw.residual.iloc[1] > 0                  # the model has the new tyres gaining time; here none was gained


def test_predictions_take_a_correction_per_race():
    from strategy_engine.model.passing import predict_undercuts
    from strategy_engine.tests.conftest import tiny_model
    model, facts = tiny_model(b1=0.15, b2=0.0, resid=0.2, pit_loss=20.0, race_laps=50)
    base = dict(season=2024, round=1, circuit="monza", era="2023-2025", attacker="B", defender="A",
                lap=20, attacker_pit=20, attacker_compound="MEDIUM", attacker_age=19, attacker_next="HARD",
                defender_compound="MEDIUM", defender_age=19, defender_next="HARD", gap=2.0, defender_pit=21,
                attacker_ahead=True, gap_after=-1.0)
    att = pd.DataFrame([{**base, "session_key": 1}, {**base, "session_key": 2}])
    corr = {1: {"at_stop_s": 5.0, "per_lap_s": 0.0}, 2: None}
    p = predict_undercuts(att, model, facts, correction=lambda sk: corr[sk]).p.to_numpy()
    plain = predict_undercuts(att, model, facts).p.to_numpy()
    assert p[0] < plain[0] - 0.3 and p[1] == plain[1]
