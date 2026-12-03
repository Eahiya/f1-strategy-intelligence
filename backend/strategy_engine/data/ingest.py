"""Discover race sessions and download their raw data."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import List

OPENF1_ENDPOINTS = ("laps", "stints", "pit", "race_control", "weather", "drivers")


@dataclass
class RaceRef:
    season: int
    round: int
    session_key: int
    meeting_key: int
    circuit: str
    circuit_name: str
    country: str
    date: str
    wiki_url: str = ""


@dataclass
class RawRace:
    laps: list = field(default_factory=list)
    stints: list = field(default_factory=list)
    pit: list = field(default_factory=list)
    race_control: list = field(default_factory=list)
    weather: list = field(default_factory=list)
    drivers: list = field(default_factory=list)
    results: list = field(default_factory=list)


def circuit_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _parse_day(s: str) -> date:
    return datetime.fromisoformat(s[:10]).date()


def discover_races(openf1, jolpica, seasons: List[int], today: date) -> List[RaceRef]:
    races: List[RaceRef] = []
    for season in seasons:
        sessions = openf1.get_json("sessions", {"year": season, "session_name": "Race"})
        schedule = jolpica.get_json(f"{season}.json", {})
        sched = schedule.get("MRData", {}).get("RaceTable", {}).get("Races", []) if schedule else []
        by_day = {_parse_day(r["date"]): r for r in sched}
        for s in sessions:
            if s.get("is_cancelled"):
                continue
            if _parse_day(s["date_end"]) >= today:
                continue
            day = _parse_day(s["date_start"])
            match = None
            for delta in (0, -1, 1):
                match = by_day.get(day + timedelta(days=delta))
                if match:
                    break
            if match is None:
                continue
            races.append(RaceRef(
                season=season, round=int(match["round"]), session_key=s["session_key"],
                meeting_key=s["meeting_key"], circuit=circuit_slug(s["circuit_short_name"]),
                circuit_name=match.get("raceName", s["circuit_short_name"]),
                country=s.get("country_name", ""), date=str(day),
                wiki_url=match.get("url", "")))
    return sorted(races, key=lambda r: (r.season, r.round))


def download_race(openf1, jolpica, ref: RaceRef) -> RawRace:
    raw = RawRace()
    for ep in OPENF1_ENDPOINTS:
        setattr(raw, ep, openf1.get_json(ep, {"session_key": ref.session_key}) or [])
    res = jolpica.get_json(f"{ref.season}/{ref.round}/results.json", {"limit": 100})
    races = res.get("MRData", {}).get("RaceTable", {}).get("Races", []) if res else []
    raw.results = races[0]["Results"] if races else []
    return raw
