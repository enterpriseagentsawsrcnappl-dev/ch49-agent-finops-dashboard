from app import tools as cost_tools
from app.tools import AccessDenied, authorize, budget_alerts, cost_per_answer, ingest_usage, iso_week, purge_expired, team_spend
from app.seed import PRICES
from app.store import MemoryStore


def _prices():
    return {p["model"]: {"input_per_1k": p["input_per_1k"], "output_per_1k": p["output_per_1k"]} for p in PRICES}


def test_cost_per_request_is_tokens_times_price():
    usage = {"model": "model-large", "input_tokens": 1000, "output_tokens": 1000}
    assert cost_tools.cost_of(usage, _prices()) == round(0.003 + 0.015, 6)


def test_ingest_rejects_unknown_team_or_model(store):
    result = ingest_usage(store, [{"request_id": "x-1", "team": "team-ghost", "model": "model-large", "day": "2026-12-02",
                                   "input_tokens": 1, "output_tokens": 1},
                                  {"request_id": "x-2", "team": "team-support", "model": "model-x", "day": "2026-12-02",
                                   "input_tokens": 1, "output_tokens": 1}])
    assert result["accepted"] == 0 and result["rejected"] == ["x-1", "x-2"]


def test_team_spend_sums_by_model(store):
    spend = team_spend(store, "team-support", "2026-12")
    assert spend["requests"] > 0 and abs(spend["total_usd"] - sum(spend["by_model"].values())) < 1e-6


def test_iso_week_is_derived_from_the_day():
    assert iso_week("2026-12-15") == "2026-W51"


def test_cost_per_answer_is_cost_over_answers(store):
    per = cost_per_answer(store, "2026-12")
    row = per["model-large"]
    assert abs(row["cost_per_answer_usd"] - row["cost_usd"] / row["answers"]) < 1e-6


def test_purge_removes_usage_older_than_13_months_only(store):
    store.put("usage", {"id": "usage-keep", "day": "2025-11-30", "team": "team-support", "model": "model-small",
                        "cost_usd": 0.001, "month": "2025-11", "week": "2025-W48", "request_id": "keep"})
    store.put("usage", {"id": "usage-drop", "day": "2025-11-28", "team": "team-support", "model": "model-small",
                        "cost_usd": 0.001, "month": "2025-11", "week": "2025-W48", "request_id": "drop"})
    assert purge_expired(store, "2026-12-29", 13) >= 2
    ids = {u["id"] for u in store.list("usage")}
    assert "usage-keep" in ids and "usage-drop" not in ids and "usage-req-old-000001" not in ids


def test_unknown_principal_and_wrong_role_are_denied(store):
    for pid, roles, code in ((None, {"finops_analyst"}, "unauthenticated"), ("lead-support", {"finops_analyst"}, "forbidden")):
        try:
            authorize(store, pid, roles)
        except AccessDenied as e:
            assert e.code == code
        else:
            raise AssertionError("access should have been denied")


def test_alerts_are_empty_when_no_team_reaches_the_threshold(store):
    assert budget_alerts(store, "2025-01", 0.8) == []
