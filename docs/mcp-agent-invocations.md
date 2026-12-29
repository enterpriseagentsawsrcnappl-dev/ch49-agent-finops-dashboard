# MCP and tool invocations: ch49

This sequence shows how an MCP host calls the read-only tools in `app/mcp_server.py`. Each tool identifies the caller by `principal_id`, runs `authorize` against the store with its allowed roles, and applies the team-lead rule where it applies. The tools only read; no budget is changed.

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "app/mcp_server.py"
  participant T as "app/tools.py"
  participant S as "app/store.py Store"
  H->>MS: cost.team_spend(principal_id, team, month)
  MS->>T: authorize(principal_id, ROLES_TEAM)
  T->>S: get principal
  alt team_lead asks for another team
    MS-->>H: PermissionError forbidden
  else analyst or own team
    MS->>T: team_spend(team, month)
    T-->>MS: spend by model
    MS-->>H: result
  end
  H->>MS: budget.alerts(principal_id, month)
  MS->>T: authorize(principal_id, ROLES_ANALYST)
  alt not finops_analyst
    MS-->>H: AccessDenied forbidden
  else finops_analyst
    MS->>T: budget_alerts(month, alert_threshold)
    MS-->>H: alerts at or above 80%
  end
```
