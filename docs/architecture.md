# Architecture: Model Routing for Latency and Quality

This diagram shows the FastAPI routes in `app/main.py` and the MCP server in `app/mcp_server.py`, which both run the `RouterAgent` in `app/agent.py` over the rule, classifier, rollout and quality functions in `app/tools.py`. The two model tiers in `app/llm.py` share one `call` interface: the offline small and large models are deterministic and drive every test, and the Bedrock tier is an AWS stand-in that only runs when the provider setting selects it. The route comes from the rule version a request is bucketed into, so model output never picks the tier.

```mermaid
flowchart LR
    Client["HTTP client (X-Principal header)"] --> API["app/main.py FastAPI routes"]
    MCPHost["MCP host (stdio)"] --> MCP["app/mcp_server.py FastMCP tools"]
    API --> Router["app/agent.py RouterAgent"]
    MCP --> Router
    API --> Tools["app/tools.py rules, rollout, rollback, report"]
    MCP --> Tools
    Router --> Tools
    Router --> Tiers["app/llm.py Tiers"]
    Tiers --> Small["OfflineSmall tier"]
    Tiers --> Large["OfflineLarge tier"]
    Tiers -. "stand-in, not run in tests" .-> Bedrock["BedrockTier (Amazon Bedrock Converse)"]
    Tools --> Store["app/store.py Store (PostgreSQL or memory)"]
    Router --> Store
```
