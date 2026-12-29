# Request Flow: Routed Answer and Rule Rollout

This sequence follows two calls. A question sent to `POST /v1/answers` is bucketed into a rule version, classified, answered by the small tier when it is simple, and falls back to the large tier if the small model raises or fails the quality check. A rule rollout at `POST /v1/routing-rules/rollout` changes only the candidate's rollout percentage, and 100 promotes the candidate to active. Each route checks the caller's role before it reads or changes anything.

```mermaid
sequenceDiagram
    participant Client as HTTP client
    participant API as app/main.py
    participant Router as RouterAgent
    participant Tools as app/tools.py
    participant Small as Small tier
    participant Large as Large tier
    participant Store as Store
    Client->>API: POST /v1/answers (X-Principal, question)
    API->>Router: answer(principal, question, request_id)
    Router->>Tools: authorize(principal, answer roles)
    Router->>Tools: effective_rule(request_id) by bucket
    Tools->>Store: pointer and rule records
    Router->>Tools: classify(question, rule)
    alt classified simple
        Router->>Small: call(question)
        alt small raises or quality below floor
            Router->>Large: call(question)
            Router->>Store: answer_log route fallback_large
        else quality at or above floor
            Router->>Store: answer_log route small
        end
    else classified complex
        Router->>Large: call(question)
        Router->>Store: answer_log route large
    end
    Router-->>API: route, answer, latency_ms, quality
    API-->>Client: 200 AnswerOut
    Client->>API: POST /v1/routing-rules/rollout (platform, percent)
    API->>Tools: authorize(platform), set_rollout(percent)
    Tools->>Store: pointer record, promoted when percent is 100
    API-->>Client: 200 PointerOut
```
