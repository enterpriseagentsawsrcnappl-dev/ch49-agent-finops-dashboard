"""Demo data: synthetic principals, teams, budgets, prices and usage. No real billing or customer data.

Prices are synthetic per-1,000-token rates for two tiers. The synthetic invoice is the usage cost plus a 0.4%
provider fee, so the reconciliation test checks that the per-request cost matches invoice totals within 2%.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.store import Store

PRINCIPALS = [
    {"id": "finops-01", "role": "finops_analyst", "name": "Synthetic FinOps analyst"},
    {"id": "lead-support", "role": "team_lead", "team": "team-support", "name": "Synthetic support team lead"},
    {"id": "platform-01", "role": "platform", "name": "Synthetic platform engineer"},
]
TEAMS = [{"id": "team-support", "name": "Support"}, {"id": "team-claims", "name": "Claims"},
         {"id": "team-marketing", "name": "Marketing"}]
BUDGETS = [{"team": "team-support", "monthly_usd": 0.60}, {"team": "team-claims", "monthly_usd": 2.00},
           {"team": "team-marketing", "monthly_usd": 10.00}]   # support is at about 81% for 2026-12: the alert case
PRICES = [{"model": "model-small", "input_per_1k": 0.0008, "output_per_1k": 0.004},
          {"model": "model-large", "input_per_1k": 0.003, "output_per_1k": 0.015}]


def synthetic_usage(start: date, weeks: int = 3) -> list[dict[str, Any]]:
    """Deterministic usage: each team, each day, a few requests per model. Plus one 2025 record for retention."""
    rows: list[dict[str, Any]] = []
    n = 0
    for w in range(weeks * 7):
        day = (start + timedelta(days=w)).isoformat()
        for ti, team in enumerate(t["id"] for t in TEAMS):
            for model, (inp, out) in (("model-small", (420, 140)), ("model-large", (1500, 600))):
                count = 2 + (ti + w) % 3 if model == "model-small" else 1 + (w + ti) % 2
                if team == "team-claims" and w >= 14:
                    count *= 2                       # a spend rise in the last week, to explain
                for _ in range(count):
                    n += 1
                    rows.append({"request_id": f"req-{n:06d}", "team": team, "model": model, "day": day,
                                 "input_tokens": inp + (n % 7) * 10, "output_tokens": out + (n % 5) * 5})
    rows.append({"request_id": "req-old-000001", "team": "team-support", "model": "model-small",
                 "day": "2025-06-01", "input_tokens": 400, "output_tokens": 120})
    return rows


def synthetic_invoices(usage: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Synthetic invoice lines per team and ISO week: usage cost plus a 0.4% provider fee."""
    totals: dict[tuple[str, str], float] = {}
    for u in usage:
        key = (u["team"], u["week"])
        totals[key] = totals.get(key, 0.0) + u["cost_usd"]
    return [{"id": f"inv-{team}-{week}", "team": team, "week": week, "total_usd": round(total * 1.004, 6)}
            for (team, week), total in sorted(totals.items())]


def seed(store: Store) -> None:
    if store.list("principal"):
        return
    for p in PRINCIPALS:
        store.put("principal", p)
    for t in TEAMS:
        store.put("team", t)
    for b in BUDGETS:
        store.put("budget", {**b, "id": b["team"]})
    for p in PRICES:
        store.put("price", p)
