# Request flow: ch49 weekly explanation

This sequence follows one call to `POST /v1/reports/weekly-explanation` from the gateway through the role check, the explainer agent, the cost tools and the store, and back as a response. The agent reads usage records, asks the model adapter to explain the facts, and writes an `explanation` record that cites the usage ids it used.

```mermaid
sequenceDiagram
  participant GW as "Gateway"
  participant API as "app/main.py"
  participant T as "app/tools.py"
  participant AG as "app/agent.py CostExplainerAgent"
  participant M as "app/llm.py Explainer"
  participant S as "app/store.py Store"
  GW->>API: POST /v1/reports/weekly-explanation (X-Principal)
  API->>T: authorize(store, principal, ROLES_ANALYST)
  T->>S: get principal
  alt unknown principal or wrong role
    API-->>GW: 401 or 403 {code, message}
  else finops_analyst
    API->>AG: explain_week(week, previous)
    AG->>T: weekly_changes(store, week, previous, top=3)
    T->>S: list usage
    T-->>AG: top changes with cited usage ids
    AG->>T: explanation_facts(changes)
    AG->>M: explain(facts)
    M-->>AG: text (emails masked)
    AG->>S: put explanation record
    AG-->>API: Explanation (text, changes, sources, trace)
    API-->>GW: 200 ExplainOut
  end
```
