from strategy_engine.data.build import build_lap_table, cleaning_funnel
from strategy_engine.tests.conftest import REF, make_raw_race


def row(df, driver, lap):
    return df[(df.driver == driver) & (df.lap == lap)].iloc[0]


def test_tire_age_accounts_for_used_tyres():
    df = build_lap_table(REF, make_raw_race(stints=(("MEDIUM", 1, 15, 3), ("HARD", 16, 30, 0))), "2023-2025")
    assert row(df, "VER", 5).tire_age == 7
    assert row(df, "VER", 16).tire_age == 0


def test_sc_window_marks_laps():
    df = build_lap_table(REF, make_raw_race(sc=(7, 9)), "2023-2025")
    assert [row(df, "VER", l).track_status for l in (6, 7, 8, 9, 10)] == ["GREEN", "SC", "SC", "SC", "GREEN"]


def test_vsc_window_marks_laps():
    df = build_lap_table(REF, make_raw_race(vsc=(11, 12)), "2023-2025")
    assert [row(df, "NOR", l).track_status for l in (10, 11, 12, 13)] == ["GREEN", "VSC", "VSC", "GREEN"]


def test_wet_and_red_flag_races_excluded():
    wet = build_lap_table(REF, make_raw_race(rainfall=True), "2023-2025")
    assert not wet.clean.any()
    assert set(wet.drop_reason[wet.lap > 1].unique()) >= {"wet_race"}
    red = build_lap_table(REF, make_raw_race(red_lap=20), "2023-2025")
    assert row(red, "LEC", 20).track_status == "RED"
    assert row(red, "LEC", 21).track_status == "RED"
    assert not row(red, "LEC", 21).clean


def test_null_lap_durations_dropped():
    df = build_lap_table(REF, make_raw_race(null_laps=((4, 10),)), "2023-2025")
    assert row(df, "NOR", 10).drop_reason == "null_time"


def test_outlier_removed():
    df = build_lap_table(REF, make_raw_race(overrides={(1, 8): 92.0}), "2023-2025")
    assert row(df, "VER", 8).drop_reason == "outlier"
    assert row(df, "VER", 9).clean


def test_pit_flags_and_finish_position():
    df = build_lap_table(REF, make_raw_race(), "2023-2025")
    assert row(df, "VER", 15).pit_in and row(df, "VER", 16).pit_out
    assert row(df, "NOR", 3).finish_pos == 2
    assert row(df, "NOR", 3).race_laps == 30 and row(df, "NOR", 3).team == "McLaren"


def test_funnel_counts_sum():
    df = build_lap_table(REF, make_raw_race(sc=(7, 9), overrides={(1, 8): 92.0}), "2023-2025")
    funnel = cleaning_funnel(df)
    assert sum(s["removed"] for s in funnel) + funnel[-1]["remaining"] == len(df)
    assert funnel[-1]["remaining"] == int(df.clean.sum())
