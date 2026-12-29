# Agentic Flow: Router Decision States

This state diagram shows how `RouterAgent.answer` in `app/agent.py` moves one question through the router. A simple question tries the small tier first, and it falls back to the large tier when the small model raises an error or the quality check is below the floor. A complex question goes straight to the large tier. Benchmark runs use the same states but skip the answer log.

```mermaid
stateDiagram-v2
    [*] --> ResolveRule: bucket request to rule version
    ResolveRule --> Classify: rule version chosen
    Classify --> SmallAttempt: label simple
    Classify --> LargeAnswer: label complex
    SmallAttempt --> SmallAnswer: quality at or above floor
    SmallAttempt --> FallbackLarge: small model error or quality below floor
    FallbackLarge --> Logged: route fallback_large
    SmallAnswer --> Logged: route small
    LargeAnswer --> Logged: route large
    Logged --> [*]
```
