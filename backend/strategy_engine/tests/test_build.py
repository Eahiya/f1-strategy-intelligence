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
    wet = build_lap_table(REF, make_raw_race(stints=(("INTERMEDIATE", 1, 10, 0), ("MEDIUM", 11, 30, 0))),
                          "2023-2025")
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


def test_rain_reading_without_wet_tyres_keeps_race():
    df = build_lap_table(REF, make_raw_race(rainfall=True), "2023-2025")
    assert "wet_race" not in set(df.drop_reason.dropna())
    assert df.clean.any()


def test_brief_wet_tyre_use_drops_only_those_laps():
    def stints(i):
        return (("INTERMEDIATE", 1, 3, 0), ("MEDIUM", 4, 30, 0)) if i == 0 else (("MEDIUM", 1, 15, 0), ("HARD", 16, 30, 0))
    df = build_lap_table(REF, make_raw_race(stints_fn=stints), "2023-2025")
    assert "wet_race" not in set(df.drop_reason.dropna())
    assert row(df, "VER", 2).drop_reason == "wet_compound"


def test_red_flag_announced_as_message_is_detected():
    raw = make_raw_race()
    raw.race_control.append({"lap_number": 20, "category": "Other", "flag": None,
                             "message": "RED FLAG - RACE SUSPENDED"})
    df = build_lap_table(REF, raw, "2023-2025")
    assert row(df, "VER", 20).track_status == "RED"


def test_safety_car_ended_by_red_flag_does_not_run_to_the_flag():
    raw = make_raw_race()
    raw.race_control += [{"lap_number": 18, "category": "SafetyCar", "flag": None, "message": "SAFETY CAR DEPLOYED"},
                         {"lap_number": 20, "category": "Other", "flag": None, "message": "RED FLAG - RACE SUSPENDED"}]
    df = build_lap_table(REF, raw, "2023-2025")
    assert [row(df, "VER", l).track_status for l in (18, 19, 20, 21, 22, 25)] == ["SC", "SC", "RED", "RED", "GREEN", "GREEN"]


def test_spurious_stint_split_is_merged():
    # Same compound, tyre age carries on: OpenF1 split the stint (e.g. SC through the pit lane).
    df = build_lap_table(REF, make_raw_race(stints=(("MEDIUM", 1, 15, 0), ("MEDIUM", 16, 30, 15))), "2023-2025")
    assert set(df[df.driver == "VER"].stint) == {1}
    assert not df.pit_in.any()
    assert not row(df, "VER", 15).clean  # the pit-lane pass is still not a representative lap
    assert row(df, "VER", 20).tire_age == 19


def test_stop_taken_from_stints_when_pit_record_is_a_lap_late():
    raw = make_raw_race()
    for p in raw.pit:
        p["lap_number"] += 1
    df = build_lap_table(REF, raw, "2023-2025")
    assert row(df, "VER", 15).pit_in and not row(df, "VER", 16).pit_in
    assert not row(df, "VER", 16).clean


def test_vsc_short_wording_detected():
    raw = make_raw_race()
    raw.race_control += [{"lap_number": 11, "category": "SafetyCar", "flag": None, "message": "VSC DEPLOYED"},
                         {"lap_number": 12, "category": "SafetyCar", "flag": None, "message": "VSC ENDING"}]
    df = build_lap_table(REF, raw, "2023-2025")
    assert [row(df, "NOR", l).track_status for l in (10, 11, 12, 13)] == ["GREEN", "VSC", "VSC", "GREEN"]


def test_vsc_upgraded_to_safety_car_ends_at_deployment():
    raw = make_raw_race()
    raw.race_control += [
        {"lap_number": 10, "category": "SafetyCar", "flag": None, "message": "VIRTUAL SAFETY CAR DEPLOYED"},
        {"lap_number": 11, "category": "SafetyCar", "flag": None, "message": "SAFETY CAR DEPLOYED"},
        {"lap_number": 14, "category": "SafetyCar", "flag": None, "message": "SAFETY CAR IN THIS LAP"}]
    df = build_lap_table(REF, raw, "2023-2025")
    assert [row(df, "VER", l).track_status for l in (9, 10, 11, 14, 15, 20)] == \
        ["GREEN", "VSC", "SC", "SC", "GREEN", "GREEN"]


def test_restart_lap_after_neutralisation_is_not_clean():
    df = build_lap_table(REF, make_raw_race(sc=(7, 9), vsc=(20, 21)), "2023-2025")
    assert row(df, "VER", 10).drop_reason == "restart"
    assert row(df, "VER", 22).drop_reason == "restart"
    assert row(df, "VER", 11).clean and row(df, "VER", 23).clean
    assert "restart" in [s["step"] for s in cleaning_funnel(df)]
