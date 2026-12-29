# MCP and Agent Invocations

This sequence shows how an MCP host calls the three tools in `app/mcp_server.py`. `route.classify` only classifies with the active rule and changes nothing. `answer.route` runs the `RouterAgent`, which checks the answer roles before it reads a rule or calls a tier. `report.latency` reads the per-route report only for the platform and product owner roles.

```mermaid
sequenceDiagram
    participant Host as "MCP host"
    participant Srv as "app/mcp_server.py FastMCP"
    participant Tools as "app/tools.py"
    participant Router as "RouterAgent"
    participant Store as "Store"
    Host->>Srv: route.classify (question)
    Srv->>Tools: classify with active rule (no record written)
    Srv-->>Host: simple or complex with score
    Host->>Srv: answer.route (principal_id, question)
    Srv->>Router: answer(principal_id, question, request_id)
    Router->>Tools: authorize(principal, answer roles)
    alt role not allowed
        Tools-->>Srv: AccessDenied
        Srv-->>Host: tool error
    else allowed
        Router->>Store: rule and answer_log records
        Srv-->>Host: route, answer, latency_ms, quality
    end
    Host->>Srv: report.latency (principal_id)
    Srv->>Tools: authorize(principal, platform or product_owner), route_report
    Tools->>Store: answer_log records
    Srv-->>Host: p50 latency and average quality by route
```
