"""Model-routing agent: classify -> route -> answer -> check -> fall back if the check fails.

A plain function-calling loop (no approval gate, so no LangGraph). The same answer logic runs for both
tiers. The route is decided by the rule version the request is bucketed into, never by model output.
A small-model exception or a failed quality check falls back to the large model, and the route is logged
as `fallback_large` so the fallback rate can be counted.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.llm import Tiers
from app.store import Store
from app.tools import ROLES_CAN_ANSWER, authorize, check_answer, classify, effective_rule, p50


@dataclass
class AnswerResult:
    route: str                 # small | large | fallback_large
    answer: str
    latency_ms: int
    quality: float
    label: str
    rule_version: int
    trace: list[str] = field(default_factory=list)


class RouterAgent:
    def __init__(self, store: Store, tiers: Tiers, settings: Settings) -> None:
        self._store = store
        self._tiers = tiers
        self._settings = settings

    def answer(self, principal_id: str | None, question: str, request_id: str, record: bool = True) -> AnswerResult:
        if record:
            authorize(self._store, principal_id, ROLES_CAN_ANSWER)
        trace: list[str] = []
        version, rule = effective_rule(self._store, request_id)
        label, score = classify(question, rule)
        trace.append(f"rule:v{version}")
        trace.append(f"classified:{label}:score={score}")

        if label == "simple":
            try:
                text, ms = self._tiers.small.call(question)
                quality = check_answer(question, text)
                trace.append(f"small:quality={quality}")
                if quality >= self._settings.quality_floor:
                    return self._finish(request_id, "small", text, ms, quality, label, version, trace, record)
                trace.append("small:failed_check")
            except Exception as exc:  # any small-model failure falls back, it is never shown as an answer
                trace.append(f"small:error:{type(exc).__name__}")
            text, ms = self._tiers.large.call(question)
            quality = check_answer(question, text)
            return self._finish(request_id, "fallback_large", text, ms, quality, label, version, trace, record)

        text, ms = self._tiers.large.call(question)
        quality = check_answer(question, text)
        return self._finish(request_id, "large", text, ms, quality, label, version, trace, record)

    def _finish(self, request_id, route, text, ms, quality, label, version, trace, record) -> AnswerResult:
        if record:
            self._store.put("answer_log", {"id": request_id, "route": route, "latency_ms": ms,
                                           "quality": quality, "rule_version": version, "label": label})
        return AnswerResult(route=route, answer=text, latency_ms=ms, quality=quality, label=label,
                            rule_version=version, trace=trace)


def run_benchmark(store: Store, tiers: Tiers, settings: Settings) -> dict[str, Any]:
    """Runs the synthetic test set twice: all-large (the baseline) and routed. Nothing is logged."""
    from app.seed import TEST_SET

    agent = RouterAgent(store, tiers, settings)
    large_ms, large_q, routed_ms, routed_q, rows = [], [], [], [], []
    for item in TEST_SET:
        text, ms = tiers.large.call(item["question"])
        large_ms.append(ms)
        large_q.append(check_answer(item["question"], text))
        result = agent.answer(None, item["question"], request_id=item["id"], record=False)
        routed_ms.append(result.latency_ms)
        routed_q.append(result.quality)
        rows.append({"id": item["id"], "route": result.route, "latency_ms": result.latency_ms, "quality": result.quality})
    base_p50, routed_p50 = p50(large_ms), p50(routed_ms)
    return {
        "items": len(TEST_SET),
        "all_large": {"p50_ms": base_p50, "avg_quality": round(statistics.fmean(large_q), 1)},
        "routed": {"p50_ms": routed_p50, "avg_quality": round(statistics.fmean(routed_q), 1)},
        "p50_reduction_pct": round(100 * (1 - routed_p50 / base_p50), 1) if base_p50 else 0.0,
        "quality_drop_points": round(statistics.fmean(large_q) - statistics.fmean(routed_q), 1),
        "rows": rows,
    }
