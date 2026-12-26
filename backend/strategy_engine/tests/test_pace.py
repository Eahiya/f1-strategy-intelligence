import numpy as np
import pandas as pd
import pytest

from strategy_engine.model.pace import fit_season, forecast_check, pre_race_pace, race_paces, team_wear_check
from strategy_engine.tests.conftest import make_lap_table


def synthetic(team_pace, seats, n_rounds=12, noise=0.15, se=0.05, seed=0, upgrade=None, field_shift=0.4,
              track_fit=0.0):
    """One season of per-race gaps. team_pace: {team: s/lap}; seats: {driver: (team, offset)};
    upgrade: (team, from_round, change)."""
    rng = np.random.default_rng(seed)
    rows = []
    for k in range(1, n_rounds + 1):
        shift = rng.normal(0, field_shift)          # the field median moves from race to race
        suits = {t: rng.normal(0, track_fit) for t in team_pace}     # some cars suit some tracks
        for drv, (team, off) in seats.items():
            t = team_pace[team] + (upgrade[2] if upgrade and team == upgrade[0] and k >= upgrade[1] else 0.0)
            rows.append(dict(season=2024, round=k, circuit=f"c{k}", session_key=k, driver=drv, team=team,
                             gap=t + suits[team] + off + shift + rng.normal(0, noise), se=se, n=30))
    return pd.DataFrame(rows)


TEAMS = {"A": 0.0, "B": 0.3, "C": 0.8}
SEATS = {"A1": ("A", 0.05), "A2": ("A", -0.05), "B1": ("B", 0.1), "B2": ("B", -0.1), "C1": ("C", 0.0),
         "C2": ("C", 0.0)}


def test_team_gaps_to_the_fastest_car_are_recovered_with_bands_that_cover_them():
    fit = fit_season(synthetic(TEAMS, SEATS))
    teams = {t["team"]: t for t in fit["teams"]}
    assert teams["A"]["gap"] == pytest.approx(0.0, abs=0.06)
    for name, truth in TEAMS.items():
        t = teams[name]
        assert t["lo"] <= truth <= t["hi"] + 1e-9, (name, t)
        assert abs(t["gap"] - truth) < 0.1
    assert [t["team"] for t in fit["teams"]] == ["A", "B", "C"]        # fastest first


def test_a_mid_season_upgrade_shows_in_the_round_by_round_pace():
    fit = fit_season(synthetic(TEAMS, SEATS, n_rounds=16, upgrade=("C", 9, -0.6)))
    c = {r["round"]: r for r in next(t for t in fit["teams"] if t["team"] == "C")["rounds"]}
    assert c[4]["gap"] > 0.6 and c[14]["gap"] < 0.4


def test_teammate_gap_is_measured_with_a_band():
    fit = fit_season(synthetic(TEAMS, SEATS, n_rounds=16))
    pair = next(p for p in fit["teammates"] if {p["driver"], p["teammate"]} == {"B1", "B2"})
    sign = 1 if pair["driver"] == "B1" else -1         # gap: driver minus teammate, s/lap (negative = faster)
    assert sign * pair["gap"] == pytest.approx(0.2, abs=0.08)
    assert pair["lo"] <= pair["gap"] <= pair["hi"]
    assert pair["races"] == 16 and 0 <= pair["faster_in"] <= 16


def test_a_driver_who_changes_team_mid_season_gets_a_seat_in_each():
    df = synthetic(TEAMS, SEATS)
    df.loc[(df.driver == "C2") & (df["round"] > 6), "team"] = "B"          # C2 moves to B; B2 drops out
    df = df[~((df.driver == "B2") & (df["round"] > 6))]
    fit = fit_season(df)
    seats = {(s["driver"], s["team"]) for s in fit["drivers"]}
    assert {("C2", "C"), ("C2", "B")} <= seats


def test_race_paces_reads_each_drivers_gap_from_the_race_fit():
    laps = make_lap_table(n_races=2, n_drivers=6, noise=0.05)     # driver d is 0.15 s/lap slower than d-1
    p = race_paces(laps, fuel=0.06, bps={"MEDIUM": 20, "HARD": 30})
    one = p[p.session_key == p.session_key.min()].set_index("driver")
    assert one.gap["D05"] - one.gap["D00"] == pytest.approx(0.75, abs=0.05)
    assert (one.se > 0).all() and (one.n >= 20).all()
    assert set(p.team) == {"T0", "T1", "T2"}


def test_forward_check_beats_the_last_race_when_races_are_noisy():
    df = synthetic(TEAMS, SEATS, n_rounds=14, noise=0.3, seed=4)
    check = forecast_check(df)
    assert check["n"] > 40
    assert check["model"] < check["last_race"]
    assert set(check) >= {"model", "last_race", "season_mean", "n", "races"}


def _wear_laps(factor_t0):
    # T0 (drivers D00, D01) wears its tyres `factor_t0` times as fast as the rest.
    laps = make_lap_table(n_races=10, n_drivers=8, noise=0.05, seed=2,
                          params={"MEDIUM": dict(offset=0.0, b1=0.06, b2=0.0, breakpoint=99),
                                  "HARD": dict(offset=0.6, b1=0.04, b2=0.0, breakpoint=99)})
    stint_start = laps.groupby(["session_key", "driver", "stint"]).lap.transform("min")
    t0 = laps.team == "T0"
    b1 = np.where(laps.compound == "MEDIUM", 0.06, 0.04)
    laps.loc[t0, "lap_time"] += (factor_t0 - 1) * b1[t0] * (laps.lap[t0] - stint_start[t0])
    return laps


def test_team_wear_factor_is_kept_only_when_a_team_really_wears_differently():
    bps = {"MEDIUM": 99, "HARD": 99}
    kept = team_wear_check(_wear_laps(1.8), fuel=0.06, bps=bps)
    assert kept["kept"] is True and kept["factors"]["T0"] > 1.3
    same = team_wear_check(_wear_laps(1.0), fuel=0.06, bps=bps)
    assert same["kept"] is False
    assert {"gain", "gain_se", "races"} <= set(same)


def test_a_car_suiting_some_tracks_is_not_read_as_the_car_changing():
    df = synthetic(TEAMS, SEATS, n_rounds=18, track_fit=0.35, seed=5)
    fit = fit_season(df)
    # 18 races barely separate a small drift from none, so the drift value itself is not pinned down
    assert fit["spreads"]["team_race"] >= 0.15 and fit["spreads"]["team_drift"] <= 0.1
    c = next(t for t in fit["teams"] if t["team"] == "C")
    trend, race = ([r[k] for r in c["rounds"]] for k in ("trend", "gap"))
    assert np.std(trend) < 0.5 * np.std(race)              # single races move; the trend much less
    check = forecast_check(df)
    assert check["model"] <= check["last_race"] and check["model"] <= check["season_mean"] * 1.02


def test_engine_serves_the_latest_season_of_an_era():
    from strategy_engine.runtime import Engine, NotFound
    fit = lambda era: {"era": era, "teams": [], "drivers": [], "teammates": [], "spreads": {}, "rounds": []}
    pace = {"seasons": {"2024": fit("2023-2025"), "2025": fit("2023-2025"), "2026": fit("2026")},
            "checks": {"2023-2025": {"forecast": {}}, "2026": {"forecast": {"n": 1}}}}
    e = Engine(pd.DataFrame(), {}, {"fuel_s_per_lap": {}}, {}, {}, [], pace=pace)
    assert e.pace(era="2023-2025")["season"] == 2025 and e.pace(era="2023-2025")["seasons"] == [2024, 2025]
    assert e.pace(season=2026)["checks"] == {"forecast": {"n": 1}} and e.pace()["season"] == 2026
    assert e.pace(season=2024, era="2026")["season"] == 2026
    with pytest.raises(NotFound):
        e.pace(season=2019)


def test_the_fastest_teams_good_and_bad_weekends_show_in_its_race_pace():
    fit = fit_season(synthetic(TEAMS, SEATS, n_rounds=18, track_fit=0.35, seed=5))
    a = next(t for t in fit["teams"] if t["team"] == "A")
    race = [r["gap"] for r in a["rounds"]]
    assert min(race) < -0.05 and max(race) > 0.05     # measured against the leading trend, so it can be either side


def test_pre_race_pace_uses_only_earlier_rounds_and_matches_the_forecast_check():
    df = synthetic(TEAMS, SEATS, n_rounds=10, seed=4)
    pre = pre_race_pace(df)
    assert set(pre.session_key) == set(range(4, 11))           # from the fourth round on
    # changing a race's own gaps cannot change its forecast
    moved = df.copy()
    moved.loc[moved["round"] == 7, "gap"] += 5.0
    a = pre[pre.session_key == 7].set_index("driver").pace
    b = pre_race_pace(moved)
    assert np.allclose(a, b[b.session_key == 7].set_index("driver").pace.loc[a.index])
    # centred per race, its error is the forecast check's
    m = df.merge(pre, on=["session_key", "driver"])
    m["p"] = m.pace - m.groupby("session_key").pace.transform("mean")
    m["g"] = m.gap - m.groupby("session_key").gap.transform("mean")
    assert np.mean(np.abs(m.p - m.g)) == pytest.approx(forecast_check(df)["model"], abs=1e-3)
