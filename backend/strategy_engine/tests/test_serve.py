import json
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

PROBE = """
import sys, json
for mod in ("lightgbm", "torch", "sqlalchemy", "app", "jax", "numpyro"):
    sys.modules[mod] = None  # importing any of these now raises ImportError
from fastapi.testclient import TestClient
from strategy_engine.serve import app
c = TestClient(app)
eras = c.get("/api/v2/eras")
pre = c.options("/api/v2/eras", headers={"Origin": "https://example.vercel.app",
                                         "Access-Control-Request-Method": "GET"})
print(json.dumps({"eras": eras.status_code, "health": c.get("/").status_code,
                  "cors": pre.headers.get("access-control-allow-origin")}))
"""


def test_slim_app_serves_engine_without_legacy_stack():
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=BACKEND, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert res["eras"] == 200 and res["health"] == 200
    assert res["cors"] in ("*", "https://example.vercel.app")
