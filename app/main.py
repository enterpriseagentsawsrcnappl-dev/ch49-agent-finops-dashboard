"""HTTP API for the FinOps dashboard. Swagger UI at /docs, OpenAPI at /openapi.json.

Callers identify themselves with the X-Principal header set by the gateway; roles decide access.
Team leads see their own team only. PRD: PRD-CH49-AGENT-FINOPS-DASHBOARD.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from typing import Any, AsyncIterator

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools as cost_tools
from app.agent import CostExplainerAgent
from app.config import Settings, get_settings
from app.llm import build_model
from app.seed import seed, synthetic_invoices, synthetic_usage
from app.store import Store, build_store
from app.tools import AccessDenied

_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state.update(store=store, settings=settings, agent=CostExplainerAgent(store, build_model(settings)))
    if not store.list("usage"):
        cost_tools.ingest_usage(store, synthetic_usage(date(2026, 12, 1)))
        for inv in synthetic_invoices(store.list("usage")):
            store.put("invoice", inv)
    mcp_server.bind_store(store)
    yield


app = FastAPI(
    title="Agent Cost Engineering and FinOps Dashboard (ch49)",
    version="0.1.0",
    description="Cost per request and per team from usage and prices, budget alerts at 80%, cost per answer by model, "
                "and a weekly plain-language explanation that cites its data. Read only; budgets are never changed. "
                "PRD: PRD-CH49-AGENT-FINOPS-DASHBOARD.",
    lifespan=lifespan,
)


class ErrorOut(BaseModel):
    code: str
    message: str


class UsageIn(BaseModel):
    request_id: str = Field(min_length=3, max_length=60)
    team: str = Field(min_length=3, max_length=40)
    model: str = Field(min_length=3, max_length=40)
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$", examples=["2026-12-15"])
    input_tokens: int = Field(ge=0, le=1_000_000)
    output_tokens: int = Field(ge=0, le=1_000_000)


class IngestOut(BaseModel):
    accepted: int
    rejected: list[str]


class SpendOut(BaseModel):
    team: str
    month: str
    requests: int
    total_usd: float
    by_model: dict[str, float]


class AlertOut(BaseModel):
    id: str
    team: str
    month: str
    budget_usd: float
    spend_usd: float
    share: float
    level: str


class ModelCostOut(BaseModel):
    answers: int
    cost_usd: float
    cost_per_answer_usd: float


class ExplainOut(BaseModel):
    week: str
    previous: str
    text: str
    changes: list[dict[str, Any]]
    sources: list[str]
    trace: list[str]


class PurgeOut(BaseModel):
    as_of: str
    retention_months: int
    removed: int


class DashboardOut(BaseModel):
    month: str
    load_ms: int
    teams: list[SpendOut]
    alerts: list[AlertOut]
    cost_per_answer: dict[str, ModelCostOut]


class PurgeIn(BaseModel):
    as_of: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class ExplainIn(BaseModel):
    week: str = Field(pattern=r"^\d{4}-W\d{2}$", examples=["2026-W51"])
    previous: str = Field(pattern=r"^\d{4}-W\d{2}$", examples=["2026-W50"])


def _principal(x_principal: str | None, roles: set[str]) -> dict[str, Any]:
    try:
        return cost_tools.authorize(_state["store"], x_principal, roles)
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


@app.post("/v1/usage", response_model=IngestOut, status_code=201, tags=["usage"],
          summary="Ingest usage records (platform). Unknown teams or models are rejected by id",
          responses={403: {"model": ErrorOut}})
def ingest(body: list[UsageIn], x_principal: str | None = Header(default=None)) -> IngestOut:
    _principal(x_principal, cost_tools.ROLES_PLATFORM)
    return IngestOut(**cost_tools.ingest_usage(_state["store"], [r.model_dump() for r in body]))


@app.get("/v1/teams/{team}/spend", response_model=SpendOut, tags=["spend"],
         summary="Spend for one team in one month, by model (team leads see their own team only)",
         responses={403: {"model": ErrorOut}})
def team_spend(team: str, month: str = Query(default="2026-12", pattern=r"^\d{4}-\d{2}$"),
               x_principal: str | None = Header(default=None)) -> SpendOut:
    principal = _principal(x_principal, cost_tools.ROLES_TEAM)
    if principal["role"] == "team_lead" and principal.get("team") != team:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "team leads see their own team only"})
    return SpendOut(**cost_tools.team_spend(_state["store"], team, month))


@app.get("/v1/budgets/alerts", response_model=list[AlertOut], tags=["budgets"],
         summary="Teams at or above 80% of budget for the month (FinOps analyst)", responses={403: {"model": ErrorOut}})
def alerts(month: str = "2026-12", x_principal: str | None = Header(default=None)) -> list[AlertOut]:
    _principal(x_principal, cost_tools.ROLES_ANALYST)
    rows = cost_tools.budget_alerts(_state["store"], month, _state["settings"].alert_threshold)
    for r in rows:
        _state["store"].put("alert", r)
    return [AlertOut(**r) for r in rows]


@app.get("/v1/models/cost-per-answer", response_model=dict[str, ModelCostOut], tags=["models"],
         summary="Cost per answer by model for the month", responses={403: {"model": ErrorOut}})
def per_answer(month: str = "2026-12", x_principal: str | None = Header(default=None)) -> dict[str, ModelCostOut]:
    _principal(x_principal, cost_tools.ROLES_ANALYST | cost_tools.ROLES_PLATFORM)
    return {k: ModelCostOut(**v) for k, v in cost_tools.cost_per_answer(_state["store"], month).items()}


@app.post("/v1/reports/weekly-explanation", response_model=ExplainOut, tags=["reports"],
          summary="Explain the top three spend changes between two weeks, citing the usage records used",
          responses={403: {"model": ErrorOut}})
def explain(body: ExplainIn, x_principal: str | None = Header(default=None)) -> ExplainOut:
    _principal(x_principal, cost_tools.ROLES_ANALYST)
    r = _state["agent"].explain_week(body.week, body.previous)
    return ExplainOut(week=r.week, previous=r.previous, text=r.text, changes=r.changes, sources=r.sources, trace=r.trace)


@app.get("/v1/dashboard", response_model=DashboardOut, tags=["dashboard"],
         summary="Dashboard data: team spend against budget, alerts, cost per answer. Team leads see their team only",
         responses={403: {"model": ErrorOut}})
def dashboard(month: str = "2026-12", x_principal: str | None = Header(default=None)) -> DashboardOut:
    import time

    started = time.monotonic()
    principal = _principal(x_principal, cost_tools.ROLES_TEAM)
    store = _state["store"]
    budgets = store.list("budget")
    if principal["role"] == "team_lead":
        budgets = [b for b in budgets if b["team"] == principal.get("team")]
    teams = [cost_tools.team_spend(store, b["team"], month) for b in budgets]
    alerts_ = [a for a in cost_tools.budget_alerts(store, month, _state["settings"].alert_threshold)
               if any(a["team"] == b["team"] for b in budgets)]
    per = cost_tools.cost_per_answer(store, month)
    return DashboardOut(month=month, load_ms=int((time.monotonic() - started) * 1000),
                        teams=[SpendOut(**t) for t in teams], alerts=[AlertOut(**a) for a in alerts_],
                        cost_per_answer={k: ModelCostOut(**v) for k, v in per.items()})


@app.post("/v1/retention/purge", response_model=PurgeOut, tags=["retention"],
          summary="Delete usage older than the retention window (platform)", responses={403: {"model": ErrorOut}})
def purge(body: PurgeIn, x_principal: str | None = Header(default=None)) -> PurgeOut:
    _principal(x_principal, cost_tools.ROLES_PLATFORM)
    s: Settings = _state["settings"]
    removed = cost_tools.purge_expired(_state["store"], body.as_of, s.retention_months)
    return PurgeOut(as_of=body.as_of, retention_months=s.retention_months, removed=removed)
