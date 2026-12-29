"""Cost explainer agent: explains last week's top spend changes in plain language and cites the data used.

A plain function-calling loop (no approval gate, so no LangGraph). The agent has read tools only. It cannot
change a budget, a price or a resource; the budget table is read, never written, by any code in this project.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.llm import Explainer
from app.store import Store
from app.tools import explanation_facts, mask_emails, weekly_changes


@dataclass
class Explanation:
    week: str
    previous: str
    text: str
    changes: list[dict[str, Any]]
    sources: list[str]
    trace: list[str] = field(default_factory=list)


class CostExplainerAgent:
    def __init__(self, store: Store, model: Explainer) -> None:
        self._store = store
        self._model = model

    def explain_week(self, week: str, previous: str) -> Explanation:
        trace = [f"read:usage:{week}", f"read:usage:{previous}"]
        changes = weekly_changes(self._store, week, previous, top=3)
        trace.append(f"changes:{len(changes)}")
        facts = explanation_facts(changes, week, previous)
        text = mask_emails(self._model.explain(facts)) if facts else "No spend changes to explain."
        sources = sorted({s for c in changes for s in c["cites"]})
        record = {"id": f"explanation-{week}", "week": week, "previous": previous, "text": text, "sources": sources}
        self._store.put("explanation", record)
        trace.append("wrote:explanation")
        return Explanation(week=week, previous=previous, text=text, changes=changes, sources=sources, trace=trace)
