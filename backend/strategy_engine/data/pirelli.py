"""Per-race Pirelli compound allocation parsed from each race's Wikipedia article."""
import re
from typing import Optional
from urllib.parse import unquote

import httpx
import pandas as pd

_SENTENCE = re.compile(r"[^.]*Pirelli[^.]*\.", re.IGNORECASE)
_COMPOUND = re.compile(r"\bC([0-6])\b")


def parse_allocation(wikitext: str) -> Optional[dict]:
    """Return {'hard','medium','soft'} C-grades from the first Pirelli sentence naming three compounds.
    Lower C-number = harder, so the three nominated compounds map to hard/medium/soft in order."""
    for sentence in _SENTENCE.findall(wikitext or ""):
        nums = sorted({int(n) for n in _COMPOUND.findall(sentence)})
        if len(nums) == 3:
            return {"hard": f"C{nums[0]}", "medium": f"C{nums[1]}", "soft": f"C{nums[2]}"}
    return None


def page_title(wiki_url: str) -> str:
    return unquote(wiki_url.rstrip("/").rsplit("/", 1)[-1])


def scrape_allocations(races, wiki_client) -> pd.DataFrame:
    """races: iterable of RaceRef with wiki_url. wiki_client: CachedClient on https://en.wikipedia.org/w."""
    rows = []
    for r in races:
        if not r.wiki_url:
            continue
        title = page_title(r.wiki_url)
        try:
            data = wiki_client.get_json("api.php", {"action": "parse", "page": title, "prop": "wikitext",
                                                    "format": "json", "redirects": 1})
        except httpx.HTTPError as e:
            print(f"[pirelli] skipped {title}: {e}", flush=True)
            continue
        text = (((data or {}).get("parse") or {}).get("wikitext") or {}).get("*", "")
        alloc = parse_allocation(text)
        if alloc:
            rows.append({"season": r.season, "round": r.round, "circuit": r.circuit, **alloc,
                         "source_url": f"https://en.wikipedia.org/wiki/{title}"})
    return pd.DataFrame(rows, columns=["season", "round", "circuit", "hard", "medium", "soft", "source_url"])
