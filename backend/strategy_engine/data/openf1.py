"""Disk-cached, rate-limited JSON client for OpenF1 and Jolpica."""
import hashlib
import json
import time
from pathlib import Path
from typing import Optional

import httpx

MAX_RETRIES = 5


class CachedClient:
    def __init__(self, base_url: str, cache_dir: Path, min_interval_s: float = 0.4,
                 transport: Optional[httpx.BaseTransport] = None, headers: Optional[dict] = None):
        self.base_url = base_url.rstrip("/")
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval_s = min_interval_s
        self._client = httpx.Client(transport=transport, timeout=60.0, headers=headers)
        self._last_request = 0.0

    def _cache_path(self, path: str, params: dict) -> Path:
        key = path.strip("/") + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        digest = hashlib.sha1(key.encode()).hexdigest()[:16]
        safe = path.strip("/").replace("/", "_")
        return self.cache_dir / f"{safe}-{digest}.json"

    def get_json(self, path: str, params: dict):
        cache = self._cache_path(path, params)
        if cache.exists():
            return json.loads(cache.read_text())
        data = self._fetch(path, params)
        cache.write_text(json.dumps(data))
        return data

    def _fetch(self, path: str, params: dict):
        url = f"{self.base_url}/{path.strip('/')}"
        for attempt in range(MAX_RETRIES + 1):
            wait = self.min_interval_s - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
            resp = self._client.get(url, params=params)
            if resp.status_code == 404:
                try:
                    body = resp.json()
                except ValueError:
                    body = None
                if isinstance(body, dict) and body.get("detail") == "No results found.":
                    return []
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == MAX_RETRIES:
                    resp.raise_for_status()
                time.sleep(2 ** attempt)
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("unreachable")
