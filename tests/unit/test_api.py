FINOPS = {"X-Principal": "finops-01"}
LEAD = {"X-Principal": "lead-support"}
PLATFORM = {"X-Principal": "platform-01"}


def test_health_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_principal_is_unauthenticated(client):
    assert client.get("/v1/budgets/alerts").status_code == 401


def test_team_lead_sees_only_their_team(client):
    assert client.get("/v1/teams/team-support/spend", headers=LEAD).status_code == 200
    assert client.get("/v1/teams/team-claims/spend", headers=LEAD).status_code == 403


def test_alerts_endpoint_reports_the_support_team(client):
    body = client.get("/v1/budgets/alerts?month=2026-12", headers=FINOPS).json()
    assert any(a["team"] == "team-support" for a in body)


def test_ingest_is_platform_only_and_validates_the_day(client):
    rec = {"request_id": "api-1", "team": "team-support", "model": "model-small", "day": "2026-12-20",
           "input_tokens": 100, "output_tokens": 50}
    assert client.post("/v1/usage", json=[rec], headers=FINOPS).status_code == 403
    assert client.post("/v1/usage", json=[rec], headers=PLATFORM).json()["accepted"] == 1
    assert client.post("/v1/usage", json=[{**rec, "day": "20-12-2026"}], headers=PLATFORM).status_code == 422


def test_weekly_explanation_endpoint_cites_sources(client):
    body = client.post("/v1/reports/weekly-explanation", json={"week": "2026-W51", "previous": "2026-W50"}, headers=FINOPS).json()
    assert body["sources"] and body["text"]


def test_dashboard_loads_quickly_and_lists_teams(client):
    body = client.get("/v1/dashboard?month=2026-12", headers=FINOPS).json()
    assert body["load_ms"] < 5000 and len(body["teams"]) == 3 and body["alerts"]


def test_retention_purge_is_platform_only(client):
    assert client.post("/v1/retention/purge", json={"as_of": "2026-12-29"}, headers=FINOPS).status_code == 403
    body = client.post("/v1/retention/purge", json={"as_of": "2026-12-29"}, headers=PLATFORM).json()
    assert body["retention_months"] == 13 and body["removed"] >= 1


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/usage", "/v1/teams/{team}/spend", "/v1/budgets/alerts", "/v1/models/cost-per-answer",
                 "/v1/reports/weekly-explanation", "/v1/dashboard", "/v1/retention/purge"):
        assert path in spec["paths"]
        assert "summary" in next(iter(spec["paths"][path].values()))
