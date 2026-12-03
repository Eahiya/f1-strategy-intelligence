"""Slim web entrypoint: serves only the strategy engine (/api/v2), without the legacy stack.

Run locally:  uvicorn strategy_engine.serve:app --port 8000
On Vercel it is the FastAPI entrypoint named in pyproject.toml.
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from strategy_engine.api import router

app = FastAPI(title="F1 Strategy Engine", version="2.0.0",
              description="Tyre model, Monte Carlo race simulator and strategy optimizer fitted on 2023-2026 data.")

# The API is public and read-only with no cookies, so any origin may call it unless narrowed.
origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["*"])
app.include_router(router)


@app.get("/")
def health():
    return {"service": "f1-strategy-engine", "status": "ok", "docs": "/docs"}
