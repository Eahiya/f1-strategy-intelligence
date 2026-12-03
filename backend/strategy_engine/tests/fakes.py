"""Test doubles for CachedClient."""


class FakeClient:
    def __init__(self, responses=None, default=None):
        self.responses = responses or {}
        self.default = [] if default is None else default
        self.calls = []

    def get_json(self, path, params):
        self.calls.append((path, dict(params)))
        for (p, match), value in self.responses.items():
            if p == path and all(params.get(k) == v for k, v in match):
                return value
        return self.default


def key(path, **match):
    return (path, tuple(sorted(match.items())))
