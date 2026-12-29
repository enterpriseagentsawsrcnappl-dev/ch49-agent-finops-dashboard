# ch49: Agent Cost Engineering and FinOps Dashboard

A cost view for agent workloads across three synthetic teams. It computes cost per request from token usage
and prices, shows team spend against budget, raises an alert when a team reaches 80% of its budget, reports
cost per answer by model, and produces a weekly plain-language explanation of the top three spend changes that
cites the usage records it used. The agent is read only: no budget, price or resource is changed.

## Architecture and flow diagrams

Full versions with notes are in [`docs/`](docs/): [architecture](docs/architecture.md), [request flow](docs/request-flow.md), [agentic flow](docs/agentic-flow.md), and [MCP and tool invocations](docs/mcp-agent-invocations.md).

```mermaid
flowchart LR
  GW["Gateway"] --> API["FastAPI routes"]
  API --> TOOLS["Cost tools"]
  API --> AGENT["CostExplainerAgent"]
  AGENT --> TOOLS
  AGENT --> LLM["Explainer (offline stand-in or Bedrock)"]
  TOOLS --> STORE["Store (memory or PostgreSQL)"]
```

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "FastAPI"
  participant AG as "CostExplainerAgent"
  participant T as "Cost tools"
  C->>API: POST /v1/reports/weekly-explanation
  API->>AG: explain_week(week, previous)
  AG->>T: weekly_changes (top 3, cited usage ids)
  AG-->>API: explanation text
  API-->>C: 200 ExplainOut
```

```mermaid
stateDiagram-v2
  [*] --> ReadUsage
  ReadUsage --> ComputeChanges
  ComputeChanges --> Explain: changes found
  ComputeChanges --> NoChanges: none
  Explain --> WriteExplanation
  NoChanges --> WriteExplanation
  WriteExplanation --> [*]
```

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "MCP server"
  participant T as "Cost tools"
  H->>MS: budget.alerts(principal_id, month)
  MS->>T: authorize (finops_analyst only)
  T-->>MS: alerts at or above 80%
  MS-->>H: result
```

## Architecture

- `app/tools.py`: cost per request (`tokens/1000 * price`), ingestion with team and model checks, team spend,
  budget alerts, cost per answer, weekly changes with supporting usage ids, retention purge (13 months), role checks.
- `app/agent.py`: `CostExplainerAgent`, a plain loop with read tools (no LangGraph; there is no approval gate).
  It writes only its own `explanation` record.
- `app/llm.py`: explainer adapter. `OfflineModel` is deterministic. `BedrockModel` uses Converse when
  `FINOPS_MODEL_PROVIDER=bedrock`.
- `app/mcp_server.py`: read-only MCP tools.
- `app/main.py`: FastAPI app. Team leads see their own team only.
- Roles: `finops_analyst` (all reads, explanation, dashboard), `team_lead` (own team), `platform` (ingest, purge).
- Store: records in PostgreSQL (`pgvector/pgvector:pg16`) via JSONB, or in memory for tests.

```
usage records -> cost_of (tokens x price) -> team_spend / cost_per_answer
                                          -> budget_alerts (>= 80%)
                                          -> weekly_changes (top 3, cites usage ids) -> explanation
```

## Endpoints

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness |
| POST | `/v1/usage` | platform | Ingest usage records (unknown teams or models are rejected by id) |
| GET | `/v1/teams/{team}/spend?month=` | finops_analyst, team_lead (own team) | Spend by model |
| GET | `/v1/budgets/alerts?month=` | finops_analyst | Teams at or above 80% of budget |
| GET | `/v1/models/cost-per-answer?month=` | finops_analyst, platform | Cost per answer by model |
| POST | `/v1/reports/weekly-explanation` | finops_analyst | Top three changes between two ISO weeks, with cited ids |
| GET | `/v1/dashboard?month=` | finops_analyst, team_lead (own team) | Teams against budget, alerts, cost per answer, `load_ms` |
| POST | `/v1/retention/purge` | platform | Delete usage older than 13 months as of a date |

Swagger UI: `/docs`. OpenAPI: `/openapi.json`. Errors use `{"code", "message"}`.

## MCP tools

- `cost.team_spend(principal_id, team, month)`: analyst, or the team's own lead.
- `budget.alerts(principal_id, month)`: analyst only.
- `model.cost_per_answer(principal_id, month)`: analyst or platform.

## Run with Docker Compose

```
docker compose up --build
curl http://localhost:19049/health/live
open http://localhost:19049/docs
```

Ports: API `19049`, Postgres `25049`. The demo database password is local-only. On start the API loads
synthetic usage for December 2026, the synthetic invoices and the budgets.

## Synthetic data and reconciliation

Prices are synthetic per-1,000-token rates for two tiers. The synthetic invoice for each team and ISO week is
the usage cost plus a 0.4% provider fee. The reconciliation test therefore checks that the token-times-price
model agrees with those invoice totals; it does not check a real invoice.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **30 passed**, line coverage **92%** of `app/`.

Acceptance criteria covered offline (names in `tests/unit/test_acceptance.py`):
- `test_cost_per_request_matches_invoice_totals_within_2_percent`
- `test_budget_alert_fires_at_80_percent_of_budget`: team-support is at about 81% for 2026-12.
- `test_weekly_explanation_cites_the_data_used`
- `test_dashboard_data_loads_in_under_5_seconds`: measured in the function, and `load_ms` in the endpoint.
- `test_usage_is_kept_for_13_months`

Safety rules tested: the agent never changes a budget (`test_agent_never_changes_a_budget`), team leads see only
their own team (`test_team_lead_sees_only_their_team`), unknown teams and models are rejected, and unknown
principals and wrong roles are denied.

## Not exercised

- AWS Cost and Usage Report, AWS Cost Explorer, Amazon Athena, Amazon QuickSight and AWS Budgets are not called.
  The data here is synthetic and comes from the seed, not from CUR. Budgets are rows in the store, not AWS Budgets.
- Amazon Bedrock (invocation logs for token usage) is reached only through `BedrockModel`, with
  `FINOPS_MODEL_PROVIDER=bedrock`. No test calls it.
- Criteria that need live AWS: cost per request against a real invoice in an AWS account, budget alerts fired in
  a test account, the 13-month retention on real storage, and the dashboard load time on QuickSight.
  Production readiness is not claimed.

## Docker check (recorded)

Run on this machine with `docker compose up -d --build`, then `docker compose down` (exit 0):

- `GET /health/live` returned `{"status":"ok"}` (HTTP 200).
- `POST /v1/usage` as `platform-01` (one synthetic record) returned HTTP 201: accepted 1, rejected none. Ingest is
  platform-only by design. The same call as `finops-01` returned HTTP 403 (`forbidden`) in the first pass, which is
  the intended role check.
- `GET /v1/dashboard?month=2026-12` as `finops-01` returned HTTP 200 (per-team spend and cost per answer).
- `GET /v1/budgets/alerts?month=2026-12` as `finops-01` returned HTTP 200 with one `warning_80` alert for
  `team-support` (spend 0.4901 of a 0.6 budget).
- `POST /v1/reports/weekly-explanation` (2026-W51 vs 2026-W50) as `finops-01` returned HTTP 200 with a cited text.
