# ch47: Model Routing for Latency and Quality

A travel customer-service router. Simple questions go to a small, fast model; complex ones go to a large
model. If the small answer fails its quality check, or the small model raises an error, the request falls
back to the large model. Routing rules are versioned, rolled out in stages (10%, then 100%), and can be
rolled back in one step.

## Architecture

- `app/tools.py`: the classifier (rules plus a small score: several asks, a long question, complex keywords),
  stable request bucketing for rollout, rule versions with `publish_rule`, `set_rollout` and `rollback`,
  the quality score (`check_answer`), the per-route report and role checks (`authorize`, deny by default).
- `app/llm.py`: two model tiers with one `call` interface. `OfflineSmall` and `OfflineLarge` are deterministic,
  with simulated latency (base plus per-word). `BedrockTier` uses the Converse API when `ROUTE_MODEL_PROVIDER=bedrock`.
  Fault injection (`fail_rate`) is on the small tier for drills.
- `app/agent.py`: `RouterAgent`, a plain function-calling loop (no approval gate, so no LangGraph).
  The route comes from the rule version a request is bucketed into, never from model output.
  Also `run_benchmark`, which runs the synthetic test set all-large and routed.
- `app/mcp_server.py`: MCP server (FastMCP) over the same tools.
- `app/main.py`: FastAPI app. `X-Principal` identifies the caller (set by the gateway).
- Roles: `customer` (ask), `platform` (rules, rollout, rollback, fault drills), `product_owner` (reports, benchmark).
- Store: records in PostgreSQL (`pgvector/pgvector:pg16`) via JSONB, or in memory for tests.

```
question -> rule version (bucket) -> classify -> simple: small -> quality check --pass--> answer
                                                                 \--fail/error--> large (fallback_large)
                                              -> complex: large -> answer
```

## Endpoints

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness |
| POST | `/v1/answers` | customer, platform, product_owner | Answer through the router; returns route, latency, quality |
| GET | `/v1/routes/report` | platform, product_owner | p50 latency and average quality by route |
| POST | `/v1/benchmarks/run` | platform, product_owner | All-large vs routed on the synthetic test set |
| GET | `/v1/routing-rules` | platform, product_owner | Active and candidate versions, rollout percentage |
| POST | `/v1/routing-rules` | platform | Publish a new rule version as a 10% candidate |
| POST | `/v1/routing-rules/rollout` | platform | Set the candidate's rollout percentage (100 promotes) |
| POST | `/v1/routing-rules/rollback` | platform | One-step rollback, returns `elapsed_ms` |
| POST | `/v1/faults/small-model` | platform | Inject small-model failures for a drill |

Swagger UI: `/docs`. OpenAPI: `/openapi.json`. Errors use `{"code", "message"}`.

## MCP tools

- `route.classify(question)`: simple or complex with the active rule (read only).
- `answer.route(principal_id, question)`: answer through the router (customer, platform or product role).
- `report.latency(principal_id)`: per-route report (platform or product role).

## Architecture and flow diagrams

Short forms are below. Full versions are in `docs/`.

```mermaid
flowchart LR
    Client["HTTP client"] --> API["app/main.py routes"]
    Host["MCP host"] --> MCP["app/mcp_server.py tools"]
    API --> Router["app/agent.py RouterAgent"]
    MCP --> Router
    Router --> Tiers["app/llm.py small and large tiers"]
    Router --> Tools["app/tools.py rules and rollout"]
    Tools --> Store["app/store.py Store"]
```

```mermaid
sequenceDiagram
    participant C as Client
    participant API as app/main.py
    participant R as RouterAgent
    participant T as Tiers
    C->>API: POST /v1/answers (X-Principal)
    API->>R: answer(principal, question)
    R->>T: small tier, or large tier on fallback
    R-->>API: route, latency_ms, quality
    API-->>C: 200 AnswerOut
```

```mermaid
stateDiagram-v2
    [*] --> Classify
    Classify --> SmallAttempt: simple
    Classify --> LargeAnswer: complex
    SmallAttempt --> SmallAnswer: quality ok
    SmallAttempt --> FallbackLarge: error or failed check
    SmallAnswer --> [*]
    FallbackLarge --> [*]
    LargeAnswer --> [*]
```

```mermaid
sequenceDiagram
    participant Host as MCP host
    participant Srv as app/mcp_server.py
    participant R as RouterAgent
    Host->>Srv: answer.route (principal_id, question)
    Srv->>R: answer, authorize(answer roles)
    R-->>Srv: route and answer, or AccessDenied
    Srv-->>Host: result or tool error
```

- [Architecture](docs/architecture.md)
- [Request flow](docs/request-flow.md)
- [Agentic flow](docs/agentic-flow.md)
- [MCP and agent invocations](docs/mcp-agent-invocations.md)

## Run with Docker Compose

```
docker compose up --build
curl http://localhost:19047/health/live
open http://localhost:19047/docs
```

Ports: API `19047`, Postgres `25047`. The demo database password is local-only.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **31 passed**, line coverage **92%** of `app/`.

Acceptance criteria covered offline:
- `test_p50_latency_is_at_least_40_percent_lower_than_all_large`: 74.2% on the synthetic set (simulated latencies).
- `test_quality_drop_is_less_than_2_points_against_all_large`: 0.0 points.
- `test_fallback_triggers_in_100_percent_of_injected_small_model_failures`
- `test_rule_rollback_takes_under_2_minutes`: in-process, milliseconds.

Other tests: the decision paths (small, large, fallback on error, fallback on a failed quality check),
deny for unknown principals and wrong roles (`test_customer_cannot_publish_a_rule`,
`test_fault_injection_is_platform_only`), staged rollout by bucket, and the MCP tool list.

Caveat: latency and quality are scored by a deterministic offline model. Quality is the share of the
question's asks the answer covers. It is a proxy, not a human or LLM-judge score. The "quality drop" of 0
shows that routing keeps multi-ask questions on the large tier; it does not measure real answer quality.

## Not exercised

- Amazon Bedrock (two tiers): only `BedrockTier` reaches it, when `ROUTE_MODEL_PROVIDER=bedrock`. No test calls it.
- AWS Lambda (router), Amazon CloudWatch (latency by model), Amazon DynamoDB (routing rules) and AWS AppConfig
  (rule rollout) are not called. Rules live in the project's store and rollout is an in-app pointer.
- Criteria that need live AWS or real load: latency measured against real Bedrock tiers, rollback timed on
  AppConfig, and the quality bar measured with real answers. Production readiness is not claimed.

## Docker check (recorded)

`docker compose up -d --build`, then: `GET /health/live` returned `{"status":"ok"}` (HTTP 200); `POST /v1/answers`
for a simple question returned `route: small` (HTTP 200); a two-ask question returned `route: large` (HTTP 200);
`POST /v1/benchmarks/run` returned `p50_reduction_pct` 74.2 and `quality_drop_points` 0.0 (HTTP 200); `/docs` HTTP 200.
Then `docker compose down`.
