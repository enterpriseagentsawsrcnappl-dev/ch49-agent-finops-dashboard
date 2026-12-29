from app.tools import explanation_facts, weekly_changes


def test_explanation_lists_the_top_three_changes(agent):
    result = agent.explain_week("2026-W51", "2026-W50")
    assert 1 <= len(result.changes) <= 3
    assert result.changes[0]["team"] == "team-claims"


def test_explanation_cites_the_usage_records_it_used(agent, store):
    result = agent.explain_week("2026-W51", "2026-W50")
    known = {u["id"] for u in store.list("usage")}
    assert result.sources and set(result.sources) <= known


def test_explanation_is_stored_with_its_sources(agent, store):
    agent.explain_week("2026-W51", "2026-W50")
    rec = store.get("explanation", "explanation-2026-W51")
    assert rec["sources"] and rec["text"]


def test_agent_never_changes_a_budget(agent, store):
    before = sorted((b["team"], b["monthly_usd"]) for b in store.list("budget"))
    agent.explain_week("2026-W51", "2026-W50")
    assert sorted((b["team"], b["monthly_usd"]) for b in store.list("budget")) == before


def test_no_change_week_gets_a_plain_message(agent):
    result = agent.explain_week("2026-W51", "2026-W51")
    assert result.changes == [] and result.text == "No spend changes to explain."


def test_facts_describe_direction_and_percentage(store):
    changes = weekly_changes(store, "2026-W51", "2026-W50")
    facts = explanation_facts(changes, "2026-W51", "2026-W50")
    assert facts and ("rose" in facts[0] or "fell" in facts[0])
    assert "%" in facts[0] and "sources:" in facts[0]
