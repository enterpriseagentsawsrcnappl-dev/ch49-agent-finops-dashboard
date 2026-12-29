"""PRD-CH49 acceptance criteria that run offline, on synthetic usage and synthetic invoices."""

import time

from app.tools import budget_alerts, team_spend


def test_cost_per_request_matches_invoice_totals_within_2_percent(store):
    for inv in store.list("invoice"):
        computed = sum(u["cost_usd"] for u in store.list("usage") if u["team"] == inv["team"] and u["week"] == inv["week"])
        assert abs(computed - inv["total_usd"]) / inv["total_usd"] <= 0.02


def test_budget_alert_fires_at_80_percent_of_budget(store):
    alerts = budget_alerts(store, "2026-12", 0.8)
    teams = {a["team"] for a in alerts}
    assert "team-support" in teams                    # about 81% of its budget
    assert "team-marketing" not in teams              # far below the threshold
    assert all(a["share"] >= 0.8 for a in alerts)


def test_weekly_explanation_cites_the_data_used(agent, store):
    result = agent.explain_week("2026-W51", "2026-W50")
    assert result.sources and all(s.startswith("usage-") for s in result.sources)


def test_dashboard_data_loads_in_under_5_seconds(store):
    started = time.monotonic()
    team_spend(store, "team-support", "2026-12")
    budget_alerts(store, "2026-12", 0.8)
    assert time.monotonic() - started < 5


def test_usage_is_kept_for_13_months(store):
    from app.tools import purge_expired

    purge_expired(store, "2026-12-29", 13)
    assert all(u["day"] >= "2025-11-29" for u in store.list("usage"))
