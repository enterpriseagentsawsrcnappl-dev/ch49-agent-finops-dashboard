# Agentic flow: ch49 CostExplainerAgent

This state diagram shows the explainer agent's loop in `app/agent.py`. It is a plain read-then-explain loop with no approval gate. The agent reads usage for two weeks, picks the top three changes, and either explains them with the model adapter or records that there is nothing to explain. Its only write is its own `explanation` record; it never changes a budget, a price or a resource.

```mermaid
stateDiagram-v2
  [*] --> ReadUsage
  ReadUsage: read usage for week and previous week
  ReadUsage --> ComputeChanges
  ComputeChanges: weekly_changes(top=3)
  ComputeChanges --> Explain: facts not empty
  ComputeChanges --> NoChanges: facts empty
  Explain: model.explain(facts), mask emails
  Explain --> WriteExplanation
  NoChanges: text = "No spend changes to explain."
  NoChanges --> WriteExplanation
  WriteExplanation: store.put("explanation")
  WriteExplanation --> [*]
```
