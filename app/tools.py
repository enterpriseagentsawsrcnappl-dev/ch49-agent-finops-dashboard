"""Cost tools: cost per request, team spend, budget alerts, cost per answer, weekly changes, retention.

Plain Python; the REST API, the MCP server and the explainer agent all call these. Nothing here changes a
budget or a resource. Budgets are read-only data for this project.
"""

from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Any

from app.store import Store

ROLES_ANALYST = {"finops_analyst"}
ROLES_TEAM = {"finops_analyst", "team_lead"}
ROLES_PLATFORM = {"platform"}
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")


class AccessDenied(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def authorize(store: Store, principal_id: str | None, roles: set[str]) -> dict[str, Any]:
    principal = store.get("principal", principal_id) if principal_id else None
    if principal is None:
        raise AccessDenied("unauthenticated", "X-Principal header is missing or unknown")
    if principal["role"] not in roles:
        raise AccessDenied("forbidden", f"role '{principal['role']}' may not perform this action")
    return principal


def cost_of(usage: dict[str, Any], prices: dict[str, dict[str, float]]) -> float:
    """Cost of one request in USD: tokens times the per-1,000-token price for its model."""
    p = prices[usage["model"]]
    return round(usage["input_tokens"] / 1000 * p["input_per_1k"] + usage["output_tokens"] / 1000 * p["output_per_1k"], 6)


def prices_by_model(store: Store) -> dict[str, dict[str, float]]:
    return {p["model"]: {"input_per_1k": p["input_per_1k"], "output_per_1k": p["output_per_1k"]} for p in store.list("price")}


def ingest_usage(store: Store, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Stores usage records (request id, team, model, tokens, day). Unknown models or teams are rejected."""
    prices = prices_by_model(store)
    teams = {t["id"] for t in store.list("team")}
    accepted, rejected = 0, []
    for r in records:
        if r["model"] not in prices or r["team"] not in teams:
            rejected.append(r["request_id"])
            continue
        rec = {**r, "id": f"usage-{r['request_id']}", "cost_usd": cost_of(r, prices), "month": r["day"][:7],
               "week": iso_week(r["day"])}
        store.put("usage", rec)
        accepted += 1
    return {"accepted": accepted, "rejected": rejected}


def iso_week(day: str) -> str:
    y, w, _ = date.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


def team_spend(store: Store, team: str, month: str) -> dict[str, Any]:
    rows = [u for u in store.list("usage") if u["team"] == team and u["month"] == month]
    by_model: dict[str, float] = {}
    for u in rows:
        by_model[u["model"]] = round(by_model.get(u["model"], 0.0) + u["cost_usd"], 6)
    return {"team": team, "month": month, "requests": len(rows), "total_usd": round(sum(by_model.values()), 6),
            "by_model": by_model}


def budget_alerts(store: Store, month: str, threshold: float) -> list[dict[str, Any]]:
    alerts = []
    for b in store.list("budget"):
        spend = team_spend(store, b["team"], month)
        share = spend["total_usd"] / b["monthly_usd"] if b["monthly_usd"] else 0.0
        if share >= threshold:
            alerts.append({"id": f"alert-{b['team']}-{month}", "team": b["team"], "month": month,
                           "budget_usd": b["monthly_usd"], "spend_usd": round(spend["total_usd"], 4),
                           "share": round(share, 3), "level": "exceeded" if share >= 1.0 else "warning_80"})
    return alerts


def cost_per_answer(store: Store, month: str) -> dict[str, dict[str, float]]:
    rows = [u for u in store.list("usage") if u["month"] == month]
    out: dict[str, dict[str, float]] = {}
    for model in sorted({u["model"] for u in rows}):
        mine = [u for u in rows if u["model"] == model]
        cost = sum(u["cost_usd"] for u in mine)
        out[model] = {"answers": len(mine), "cost_usd": round(cost, 6), "cost_per_answer_usd": round(cost / len(mine), 6)}
    return out


def weekly_changes(store: Store, week: str, previous: str, top: int = 3) -> list[dict[str, Any]]:
    """Top changes in cost between two weeks, per team and model, with the usage ids that support each figure."""
    def agg(w: str) -> dict[tuple[str, str], dict[str, Any]]:
        out: dict[tuple[str, str], dict[str, Any]] = {}
        for u in store.list("usage"):
            if u["week"] != w:
                continue
            key = (u["team"], u["model"])
            row = out.setdefault(key, {"cost_usd": 0.0, "ids": []})
            row["cost_usd"] += u["cost_usd"]
            row["ids"].append(u["id"])
        return out

    now, before = agg(week), agg(previous)
    changes = []
    for key in sorted(set(now) | set(before)):
        cur = now.get(key, {"cost_usd": 0.0, "ids": []})
        prev = before.get(key, {"cost_usd": 0.0, "ids": []})
        delta = round(cur["cost_usd"] - prev["cost_usd"], 6)
        pct = round(100 * delta / prev["cost_usd"], 1) if prev["cost_usd"] else None
        changes.append({"team": key[0], "model": key[1], "from_usd": round(prev["cost_usd"], 6),
                        "to_usd": round(cur["cost_usd"], 6), "change_usd": delta, "change_pct": pct,
                        "cites": sorted(cur["ids"][:5] + prev["ids"][:5])})
    changes = [c for c in changes if c["change_usd"] != 0]      # unchanged lines are not changes
    changes.sort(key=lambda c: -abs(c["change_usd"]))
    return changes[:top]


def purge_expired(store: Store, as_of: str, months: int) -> int:
    """Deletes usage older than the retention window (default 13 months) relative to as_of."""
    d = date.fromisoformat(as_of)
    y, m = d.year, d.month - months
    while m <= 0:
        m += 12
        y -= 1
    cutoff = date(y, m, min(d.day, calendar.monthrange(y, m)[1])).isoformat()
    removed = 0
    for u in store.list("usage"):
        if u["day"] < cutoff:
            store.delete("usage", u["id"])
            removed += 1
    return removed


def explanation_facts(changes: list[dict[str, Any]], week: str, previous: str) -> list[str]:
    facts = []
    for c in changes:
        direction = "rose" if c["change_usd"] > 0 else "fell"
        pct = "n/a" if c["change_pct"] is None else f"{abs(c['change_pct']):.1f}%"
        facts.append(f"{c['team']} spend on {c['model']} {direction} by ${abs(c['change_usd']):.4f} ({pct}) "
                     f"from {previous} to {week}; sources: {', '.join(c['cites'][:3])}.")
    return facts


def mask_emails(text: str) -> str:
    return EMAIL_RE.sub("[email masked]", text)
