import asyncio

from app import mcp_server
from app.store import MemoryStore
from app.seed import seed, synthetic_usage
from app import tools as cost_tools
from datetime import date


def _bind():
    s = MemoryStore()
    seed(s)
    cost_tools.ingest_usage(s, synthetic_usage(date(2026, 12, 1)))
    mcp_server.bind_store(s)


def test_mcp_server_exposes_three_read_only_cost_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"cost.team_spend", "budget.alerts", "model.cost_per_answer"}


def test_mcp_budget_alerts_for_the_analyst():
    _bind()
    assert "team-support" in str(asyncio.run(mcp_server.mcp.call_tool("budget.alerts", {"principal_id": "finops-01", "month": "2026-12"})))
