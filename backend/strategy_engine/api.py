"""FastAPI router for the real-data strategy engine (/api/v2)."""
from functools import lru_cache
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from strategy_engine.config import ARTIFACT_DIR
from strategy_engine.runtime import Engine, Illegal, NotFound

router = APIRouter(prefix="/api/v2", tags=["strategy-engine"])


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return Engine.load(ARTIFACT_DIR)


class OptimizeBody(BaseModel):
    era: str
    circuit: str
    sc_per_race: Optional[float] = Field(None, ge=0, le=3)
    pit_loss_s: Optional[float] = Field(None, ge=5, le=60)


class SimulateBody(OptimizeBody):
    compounds: List[str] = Field(..., min_length=2, max_length=5)
    pit_laps: List[int] = Field(..., min_length=1, max_length=4)


class PlanBody(BaseModel):
    compounds: List[str] = Field(..., min_length=2, max_length=5)
    pit_laps: List[int] = Field(..., min_length=1, max_length=4)


class SampleRaceBody(OptimizeBody):
    plans: List[PlanBody] = Field(..., min_length=1, max_length=4)
    race: Optional[int] = Field(None, ge=0, lt=2000)


def _call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except NotFound as e:
        raise HTTPException(404, str(e.args[0]))
    except Illegal as e:
        raise HTTPException(422, str(e))


@router.get("/eras")
def eras(engine: Engine = Depends(get_engine)):
    return engine.eras()


@router.get("/circuits")
def circuits(era: str, engine: Engine = Depends(get_engine)):
    return _call(engine.circuits, era)


@router.get("/circuits/{circuit}/degradation")
def degradation(circuit: str, era: str, engine: Engine = Depends(get_engine)):
    return _call(engine.degradation, era, circuit)


@router.get("/circuits/{circuit}/track")
def track(circuit: str, engine: Engine = Depends(get_engine)):
    return _call(engine.track, circuit)


@router.post("/strategy/optimize")
def optimize(body: OptimizeBody, engine: Engine = Depends(get_engine)):
    return _call(engine.optimize, body.era, body.circuit, body.sc_per_race, body.pit_loss_s)


@router.post("/strategy/simulate")
def simulate(body: SimulateBody, engine: Engine = Depends(get_engine)):
    return _call(engine.simulate, body.era, body.circuit, body.compounds, body.pit_laps,
                 body.sc_per_race, body.pit_loss_s)


@router.post("/strategy/sample-race")
def sample_race(body: SampleRaceBody, engine: Engine = Depends(get_engine)):
    return _call(engine.sample_race, body.era, body.circuit, [p.model_dump() for p in body.plans], body.race,
                 body.sc_per_race, body.pit_loss_s)


class CompareBody(OptimizeBody):
    plans: List[PlanBody] = Field(..., min_length=2, max_length=2)


@router.post("/strategy/compare")
def compare(body: CompareBody, engine: Engine = Depends(get_engine)):
    return _call(engine.compare, body.era, body.circuit, [p.model_dump() for p in body.plans],
                 body.sc_per_race, body.pit_loss_s)


class CarBody(BaseModel):
    compound: str
    age: int = Field(..., ge=0, le=70)
    next: str


class UndercutBody(BaseModel):
    era: str
    circuit: str
    lap: int = Field(..., ge=1, le=90)
    gap_s: float = Field(..., ge=0, le=30)
    you: CarBody
    them: CarBody
    pace_s: float = Field(0.0, ge=-3, le=3)


@router.post("/strategy/undercut")
def undercut(body: UndercutBody, engine: Engine = Depends(get_engine)):
    return _call(engine.undercut, body.era, body.circuit, body.lap, body.gap_s, body.you.model_dump(),
                 body.them.model_dump(), body.pace_s)


class FieldBody(BaseModel):
    era: str
    circuit: str
    plan: PlanBody
    start: int = Field(..., ge=1, le=30)
    driver: Optional[str] = Field(None, max_length=8)
    pace_s: float = Field(0.0, ge=-3, le=3)


@router.post("/strategy/field")
def field_race(body: FieldBody, engine: Engine = Depends(get_engine)):
    return _call(engine.field, body.era, body.circuit, body.plan.model_dump(), body.start, body.driver, body.pace_s)


class FieldRankBody(BaseModel):
    era: str
    circuit: str
    start: int = Field(..., ge=1, le=30)
    driver: Optional[str] = Field(None, max_length=8)
    pace_s: float = Field(0.0, ge=-3, le=3)


@router.post("/strategy/field/rank")
def field_rank(body: FieldRankBody, engine: Engine = Depends(get_engine)):
    return _call(engine.field_ranking, body.era, body.circuit, body.start, body.driver, body.pace_s)


@router.get("/races")
def races(era: str, engine: Engine = Depends(get_engine)):
    return _call(engine.races, era)


@router.get("/races/{season}/{rnd}/replay")
def replay(season: int, rnd: int, engine: Engine = Depends(get_engine)):
    return _call(engine.replay, season, rnd)


@router.get("/races/{season}/{rnd}/trace")
def trace(season: int, rnd: int, engine: Engine = Depends(get_engine)):
    return _call(engine.trace, season, rnd)


@router.get("/pace")
def pace(season: Optional[int] = None, era: Optional[str] = None, engine: Engine = Depends(get_engine)):
    return _call(engine.pace, season, era)


@router.get("/model/report")
def report(engine: Engine = Depends(get_engine)):
    return engine.report()
