from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main
from app import tools as cost_tools
from app.agent import CostExplainerAgent
from app.llm import OfflineModel
from app.seed import seed, synthetic_invoices, synthetic_usage
from app.store import MemoryStore


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    cost_tools.ingest_usage(s, synthetic_usage(date(2026, 12, 1)))
    for inv in synthetic_invoices(s.list("usage")):
        s.put("invoice", inv)
    return s


@pytest.fixture
def agent(store):
    return CostExplainerAgent(store, OfflineModel())


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c
