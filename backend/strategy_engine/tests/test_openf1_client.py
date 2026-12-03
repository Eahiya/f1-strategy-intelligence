import httpx
import pytest

from strategy_engine.data.openf1 import CachedClient


def make_client(tmp_path, handler):
    return CachedClient("https://api.example.com/v1", tmp_path, min_interval_s=0,
                        transport=httpx.MockTransport(handler))


def test_second_call_served_from_cache(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url)
        return httpx.Response(200, json=[{"lap": 1}])

    c = make_client(tmp_path, handler)
    a = c.get_json("laps", {"session_key": 1, "driver_number": 4})
    b = c.get_json("laps", {"driver_number": 4, "session_key": 1})
    assert a == b == [{"lap": 1}]
    assert len(calls) == 1


def test_no_results_returns_empty_list(tmp_path):
    c = make_client(tmp_path, lambda r: httpx.Response(404, json={"detail": "No results found."}))
    assert c.get_json("race_control", {"session_key": 1}) == []


def test_retries_on_429_then_succeeds(tmp_path, monkeypatch):
    monkeypatch.setattr("strategy_engine.data.openf1.time.sleep", lambda s: None)
    responses = [httpx.Response(429), httpx.Response(429), httpx.Response(200, json={"ok": True})]
    calls = []

    def handler(request):
        calls.append(1)
        return responses[len(calls) - 1]

    c = make_client(tmp_path, handler)
    assert c.get_json("x", {}) == {"ok": True}
    assert len(calls) == 3


def test_gives_up_after_5_retries(tmp_path, monkeypatch):
    monkeypatch.setattr("strategy_engine.data.openf1.time.sleep", lambda s: None)
    c = make_client(tmp_path, lambda r: httpx.Response(500))
    with pytest.raises(httpx.HTTPStatusError):
        c.get_json("x", {})
