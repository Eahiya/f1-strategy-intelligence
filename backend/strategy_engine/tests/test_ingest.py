from datetime import date

from strategy_engine.data.ingest import RaceRef, circuit_slug, discover_races, download_race
from strategy_engine.tests.fakes import FakeClient, key


def session(sk, day, name="Monza", cancelled=False, end=None):
    return {"session_key": sk, "meeting_key": sk + 1000, "date_start": f"{day}T13:00:00+00:00",
            "date_end": end or f"{day}T15:00:00+00:00", "circuit_short_name": name,
            "country_name": "Italy", "location": name, "year": 2024, "is_cancelled": cancelled}


def jolpica_schedule(rounds):
    return {"MRData": {"RaceTable": {"Races": [
        {"round": str(r), "date": d, "raceName": n, "Circuit": {"circuitName": n + " circuit"}}
        for r, d, n in rounds]}}}


def make_clients(sessions, rounds):
    openf1 = FakeClient({key("sessions", year=2024, session_name="Race"): sessions})
    jolpica = FakeClient({key("2024.json"): jolpica_schedule(rounds)})
    return openf1, jolpica


def test_discover_skips_cancelled_and_future_sessions():
    sessions = [session(1, "2024-09-01"), session(2, "2024-09-08", cancelled=True),
                session(3, "2024-12-20", end="2024-12-20T15:00:00+00:00")]
    openf1, jolpica = make_clients(sessions, [(16, "2024-09-01", "Italian Grand Prix"),
                                              (17, "2024-09-08", "X"), (18, "2024-12-20", "Y")])
    races = discover_races(openf1, jolpica, [2024], today=date(2024, 12, 1))
    assert [r.session_key for r in races] == [1]


def test_round_matched_by_date():
    openf1, jolpica = make_clients([session(9590, "2024-09-01")],
                                   [(15, "2024-08-25", "Dutch Grand Prix"), (16, "2024-09-01", "Italian Grand Prix")])
    (race,) = discover_races(openf1, jolpica, [2024], today=date(2025, 1, 1))
    assert race.round == 16
    assert race.circuit_name == "Italian Grand Prix"


def test_circuit_slug():
    assert circuit_slug("Monte Carlo") == "monte-carlo"
    assert circuit_slug("Yas Marina Circuit") == "yas-marina-circuit"
    assert circuit_slug("Spa-Francorchamps") == "spa-francorchamps"


def test_download_race_requests_all_endpoints():
    ref = RaceRef(2024, 16, 9590, 1244, "monza", "Italian Grand Prix", "Italy", "2024-09-01")
    openf1, jolpica = FakeClient(), FakeClient(default={"MRData": {"RaceTable": {"Races": []}}})
    raw = download_race(openf1, jolpica, ref)
    paths = {p for p, params in openf1.calls if params.get("session_key") == 9590}
    assert paths == {"laps", "stints", "pit", "race_control", "weather", "drivers"}
    assert jolpica.calls[0][0] == "2024/16/results.json"
    assert raw.results == []
