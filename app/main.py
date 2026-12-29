"""HTTP API for the routing project. Swagger UI at /docs, OpenAPI at /openapi.json.

Callers identify themselves with the X-Principal header set by the gateway; roles decide access.
PRD: PRD-CH47-MODEL-ROUTING-LATENCY.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools as route_tools
from app.agent import RouterAgent, run_benchmark
from app.config import Settings, get_settings
from app.llm import build_tiers
from app.seed import seed
from app.store import Store, build_store
from app.tools import AccessDenied, RouteRule

_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    route_tools.pointer(store)
    tiers = build_tiers(settings)
    _state.update(store=store, settings=settings, tiers=tiers, agent=RouterAgent(store, tiers, settings))
    mcp_server.bind(store)
    yield


app = FastAPI(
    title="Model Routing for Latency and Quality (ch47)",
    version="0.1.0",
    description="Routes simple travel questions to a small model and complex ones to a large model, falls back "
                "when the small answer fails its check, and rolls out rule changes in stages with a one-step rollback. "
                "PRD: PRD-CH47-MODEL-ROUTING-LATENCY.",
    lifespan=lifespan,
)


class ErrorOut(BaseModel):
    code: str
    message: str


class AnswerIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000, examples=["Do I need a visa for a short trip to Japan?"])
    request_id: str | None = Field(default=None, max_length=80)


class AnswerOut(BaseModel):
    route: str = Field(description="small, large or fallback_large")
    answer: str
    latency_ms: int
    quality: float = Field(description="0-100: share of the question's asks the answer covers")
    label: str
    rule_version: int
    trace: list[str]


class RuleIn(BaseModel):
    complexity_threshold: int = Field(ge=1, le=5, default=2)
    complex_keywords: list[str] = Field(default_factory=lambda: list(route_tools.COMPLEX_KEYWORDS), max_length=30)
    long_question_words: int = Field(ge=5, le=100, default=14)


class RolloutIn(BaseModel):
    percent: int = Field(ge=0, le=100)


class FaultIn(BaseModel):
    fail_rate: float = Field(ge=0.0, le=1.0, description="Share of small-model calls that raise (drills only)")


class PointerOut(BaseModel):
    active_version: int
    previous_version: int | None
    candidate_version: int | None
    rollout_percent: int


class RollbackOut(PointerOut):
    elapsed_ms: int


class ReportRow(BaseModel):
    count: int
    p50_ms: float
    avg_quality: float


class BenchmarkOut(BaseModel):
    items: int
    all_large: dict[str, float]
    routed: dict[str, float]
    p50_reduction_pct: float
    quality_drop_points: float
    rows: list[dict[str, Any]]


def _authorize(roles: set[str], x_principal: str | None) -> None:
    try:
        route_tools.authorize(_state["store"], x_principal, roles)
    except AccessDenied as exc:
        status = 401 if exc.code == "unauthenticated" else 403
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail)


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, str]:
    s: Settings = _state["settings"]
    return {"status": "ok", "model": s.model_provider, "store": "postgres" if s.database_url else "memory"}


@app.post("/v1/answers", response_model=AnswerOut, tags=["answers"],
          summary="Answer a travel question through the router (with fallback)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 502: {"model": ErrorOut}})
def answer(body: AnswerIn, x_principal: str | None = Header(default=None)) -> AnswerOut:
    _authorize(route_tools.ROLES_CAN_ANSWER, x_principal)
    try:
        r = _state["agent"].answer(x_principal, body.question, body.request_id or uuid.uuid4().hex)
    except Exception as exc:
        raise HTTPException(status_code=502, detail={"code": "model_failed", "message": f"answer failed: {type(exc).__name__}"})
    return AnswerOut(route=r.route, answer=r.answer, latency_ms=r.latency_ms, quality=r.quality, label=r.label,
                     rule_version=r.rule_version, trace=r.trace)


@app.get("/v1/routes/report", response_model=dict[str, ReportRow], tags=["reports"],
         summary="p50 latency and average quality by route", responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def report(x_principal: str | None = Header(default=None)) -> dict[str, ReportRow]:
    _authorize(route_tools.ROLES_CAN_READ_REPORTS, x_principal)
    return {k: ReportRow(**v) for k, v in route_tools.route_report(_state["store"]).items()}


@app.post("/v1/benchmarks/run", response_model=BenchmarkOut, tags=["reports"],
          summary="Run the synthetic test set: all-large baseline vs routed", responses={403: {"model": ErrorOut}})
def benchmark(x_principal: str | None = Header(default=None)) -> BenchmarkOut:
    _authorize(route_tools.ROLES_CAN_READ_REPORTS, x_principal)
    return BenchmarkOut(**run_benchmark(_state["store"], _state["tiers"], _state["settings"]))


@app.get("/v1/routing-rules", response_model=PointerOut, tags=["routing rules"],
         summary="Active and candidate rule versions with the rollout percentage", responses={403: {"model": ErrorOut}})
def get_rules(x_principal: str | None = Header(default=None)) -> PointerOut:
    _authorize(route_tools.ROLES_CAN_READ_REPORTS, x_principal)
    return PointerOut(**route_tools.pointer(_state["store"]))


@app.post("/v1/routing-rules", response_model=dict[str, Any], status_code=201, tags=["routing rules"],
          summary="Publish a new rule version as a candidate at 10% rollout", responses={403: {"model": ErrorOut}})
def publish(body: RuleIn, x_principal: str | None = Header(default=None)) -> dict[str, Any]:
    principal = x_principal or ""
    _authorize(route_tools.ROLES_CAN_CHANGE_RULES, x_principal)
    rule = RouteRule(body.complexity_threshold, tuple(body.complex_keywords), body.long_question_words)
    return route_tools.publish_rule(_state["store"], principal, rule)


@app.post("/v1/routing-rules/rollout", response_model=PointerOut, tags=["routing rules"],
          summary="Set the candidate's rollout percentage (100 promotes it)",
          responses={403: {"model": ErrorOut}, 409: {"model": ErrorOut}})
def rollout(body: RolloutIn, x_principal: str | None = Header(default=None)) -> PointerOut:
    _authorize(route_tools.ROLES_CAN_CHANGE_RULES, x_principal)
    try:
        return PointerOut(**route_tools.set_rollout(_state["store"], body.percent))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "no_candidate", "message": str(exc)})


@app.post("/v1/routing-rules/rollback", response_model=RollbackOut, tags=["routing rules"],
          summary="Roll back in one step (drop the candidate, or return to the previous version)",
          responses={403: {"model": ErrorOut}})
def rollback(x_principal: str | None = Header(default=None)) -> RollbackOut:
    _authorize(route_tools.ROLES_CAN_CHANGE_RULES, x_principal)
    result, seconds = route_tools.timed(route_tools.rollback, _state["store"])
    return RollbackOut(**result, elapsed_ms=int(seconds * 1000))


@app.post("/v1/faults/small-model", response_model=dict[str, float], tags=["drills"],
          summary="Inject small-model failures for a fallback drill (platform only)", responses={403: {"model": ErrorOut}})
def inject_fault(body: FaultIn, x_principal: str | None = Header(default=None)) -> dict[str, float]:
    _authorize(route_tools.ROLES_CAN_CHANGE_RULES, x_principal)
    _state["tiers"].small.fail_rate = body.fail_rate
    return {"fail_rate": body.fail_rate}
