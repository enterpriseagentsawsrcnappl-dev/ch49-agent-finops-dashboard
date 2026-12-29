# Architecture: ch49 Agent Cost Engineering and FinOps Dashboard

This diagram shows the components of the FinOps service and how they relate. The FastAPI app in `app/main.py` calls the cost tools, the explainer agent and the store. The MCP server exposes read-only tools over the same cost functions. The model adapter defaults to a local `OfflineModel` stand-in; `BedrockModel` is the optional Amazon Bedrock path.

```mermaid
flowchart LR
  GW["Gateway (X-Principal header)"] --> API["app/main.py FastAPI routes"]
  MCPH["MCP host"] --> MCP["app/mcp_server.py FastMCP tools"]
  API --> TOOLS["app/tools.py cost tools"]
  API --> AGENT["app/agent.py CostExplainerAgent"]
  MCP --> TOOLS
  AGENT --> TOOLS
  AGENT --> LLM["app/llm.py Explainer adapter"]
  LLM --> OFF["OfflineModel (local stand-in, default)"]
  LLM --> BED["BedrockModel (Amazon Bedrock, optional)"]
  TOOLS --> STORE["app/store.py Store"]
  AGENT --> STORE
  STORE --> MEM["MemoryStore (tests and demo)"]
  STORE --> PG["PostgreSQL JSONB (pgvector image in compose)"]
  CFG["app/config.py Settings"] --> API
  CFG --> TOOLS
```
