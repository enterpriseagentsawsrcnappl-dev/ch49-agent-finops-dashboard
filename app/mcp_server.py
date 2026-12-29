"""MCP server exposing the cost tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
The caller is identified by `principal_id`, set by the MCP host from its verified session.
Every tool here is read only; no tool changes a budget.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as cost_tools
from app.config import get_settings
from app.store import Store, build_store

mcp = FastMCP("agent-finops")
_store: Store | None = None


def bind_store(store: Store) -> None:
    global _store
    _store = store


def _s() -> Store:
    global _store
    if _store is None:
        bind_store(build_store(get_settings().database_url))
    assert _store is not None
    return _store


@mcp.tool(name="cost.team_spend")
def team_spend(principal_id: str, team: str, month: str) -> dict[str, Any]:
    """Spend for one team in one month (YYYY-MM), by model. FinOps analyst, or the team's own lead."""
    principal = cost_tools.authorize(_s(), principal_id, cost_tools.ROLES_TEAM)
    if principal["role"] == "team_lead" and principal.get("team") != team:
        raise PermissionError("forbidden: team leads see their own team only")
    return cost_tools.team_spend(_s(), team, month)


@mcp.tool(name="budget.alerts")
def budget_alerts(principal_id: str, month: str) -> list[dict[str, Any]]:
    """Teams at or above the alert threshold for the month. FinOps analyst only."""
    cost_tools.authorize(_s(), principal_id, cost_tools.ROLES_ANALYST)
    return cost_tools.budget_alerts(_s(), month, get_settings().alert_threshold)


@mcp.tool(name="model.cost_per_answer")
def cost_per_answer(principal_id: str, month: str) -> dict[str, Any]:
    """Cost per answer by model for the month. FinOps analyst or platform."""
    cost_tools.authorize(_s(), principal_id, cost_tools.ROLES_ANALYST | cost_tools.ROLES_PLATFORM)
    return cost_tools.cost_per_answer(_s(), month)


if __name__ == "__main__":
    mcp.run()
