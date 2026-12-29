"""Tools for the routing project: classification, rule versions with staged rollout, scoring, reporting.

Plain Python; the REST API, the MCP server and the agent all call these. Caller roles are checked
here, not in the model. Rule changes are versioned records; rollback is one pointer change.
"""

from __future__ import annotations

import hashlib
import re
import statistics
import time
from dataclasses import dataclass
from typing import Any

from app.store import Store

COMPLEX_KEYWORDS = ("refund", "cancel", "visa", "multi-city", "compensation", "complaint", "change booking", "rebook")
ROLES_CAN_ANSWER = {"customer", "platform", "product_owner"}
ROLES_CAN_CHANGE_RULES = {"platform"}
ROLES_CAN_READ_REPORTS = {"platform", "product_owner"}


class AccessDenied(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def authorize(store: Store, principal_id: str | None, roles: set[str]) -> dict[str, Any]:
    principal = store.get("principal", principal_id) if principal_id else None
    if principal is None:
        raise AccessDenied("unauthenticated", "X-Principal header is missing or unknown")
    if principal["role"] not in roles:
        raise AccessDenied("forbidden", f"role '{principal['role']}' may not perform this action")
    return principal


def facets(question: str) -> list[str]:
    """The asks in a question: split on ' and ', ' also ' and ';'. A simple question has one facet."""
    parts = [p for p in re.split(r"\s+and\s+|\s+also\s+|;", question) if p.strip()]
    return parts or [question]


@dataclass(frozen=True)
class RouteRule:
    complexity_threshold: int = 2
    complex_keywords: tuple[str, ...] = COMPLEX_KEYWORDS
    long_question_words: int = 14

    def as_dict(self) -> dict[str, Any]:
        return {"complexity_threshold": self.complexity_threshold, "complex_keywords": list(self.complex_keywords),
                "long_question_words": self.long_question_words}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RouteRule":
        return cls(d["complexity_threshold"], tuple(d["complex_keywords"]), d["long_question_words"])


def classify(question: str, rule: RouteRule) -> tuple[str, int]:
    """Rules plus a small score: several asks, a long question and complex keywords each add to the score."""
    text = question.lower()
    score = 0
    if len(facets(question)) >= 2:
        score += 2
    if len(question.split()) >= rule.long_question_words:
        score += 1
    score += min(2, sum(kw in text for kw in rule.complex_keywords))
    return ("complex" if score >= rule.complexity_threshold else "simple"), score


def bucket(request_id: str) -> int:
    """Stable 0-99 bucket for staged rollout: the same request id always gets the same rule version."""
    return int(hashlib.sha256(request_id.encode()).hexdigest()[:8], 16) % 100


def pointer(store: Store) -> dict[str, Any]:
    p = store.get("routing_pointer", "active")
    if p is None:
        base = {"id": "active", "active_version": 1, "previous_version": None, "candidate_version": None,
                "rollout_percent": 0}
        store.put("routing_rule", {"id": "v1", "version": 1, "rule": RouteRule().as_dict(), "status": "active"})
        p = store.put("routing_pointer", base)
    return p


def effective_rule(store: Store, request_id: str) -> tuple[int, RouteRule]:
    p = pointer(store)
    version = p["active_version"]
    if p["candidate_version"] is not None and bucket(request_id) < p["rollout_percent"]:
        version = p["candidate_version"]
    rec = store.get("routing_rule", f"v{version}")
    return version, RouteRule.from_dict(rec["rule"])


def publish_rule(store: Store, principal: str, rule: RouteRule) -> dict[str, Any]:
    """Creates a new version as a candidate at 10% rollout. Promotion and rollback are separate steps."""
    versions = store.list("routing_rule")
    version = max(v["version"] for v in versions) + 1
    store.put("routing_rule", {"id": f"v{version}", "version": version, "rule": rule.as_dict(),
                               "status": "candidate", "published_by": principal})
    p = pointer(store)
    p["candidate_version"] = version
    p["rollout_percent"] = 10
    store.put("routing_pointer", p)
    return store.get("routing_rule", f"v{version}")


def set_rollout(store: Store, percent: int) -> dict[str, Any]:
    p = pointer(store)
    if p["candidate_version"] is None:
        raise ValueError("no candidate rule to roll out")
    p["rollout_percent"] = percent
    if percent >= 100:                      # promote: the candidate becomes the active version
        p["previous_version"] = p["active_version"]
        p["active_version"] = p["candidate_version"]
        p["candidate_version"] = None
        p["rollout_percent"] = 0
        rec = store.get("routing_rule", f"v{p['active_version']}")
        store.put("routing_rule", {**rec, "status": "active"})
    store.put("routing_pointer", p)
    return p


def rollback(store: Store) -> dict[str, Any]:
    """One step: drop the candidate, or return to the previous active version. Timed by the caller."""
    p = pointer(store)
    if p["candidate_version"] is not None:
        p["candidate_version"] = None
        p["rollout_percent"] = 0
    elif p["previous_version"] is not None:
        p["active_version"], p["previous_version"] = p["previous_version"], p["active_version"]
    store.put("routing_pointer", p)
    return p


def check_answer(question: str, answer: str) -> float:
    """Quality score 0-100: share of the question's facets the answer covers."""
    parts = facets(question)
    covered = sum(1 for i in range(len(parts)) if f"Point {i + 1}:" in answer)
    return round(100 * covered / len(parts), 1)


def p50(values: list[float]) -> float:
    return round(statistics.median(values), 1) if values else 0.0


def route_report(store: Store) -> dict[str, Any]:
    logs = store.list("answer_log")
    out: dict[str, Any] = {}
    for route in sorted({log["route"] for log in logs}):
        rows = [log for log in logs if log["route"] == route]
        out[route] = {"count": len(rows), "p50_ms": p50([r["latency_ms"] for r in rows]),
                      "avg_quality": round(statistics.fmean(r["quality"] for r in rows), 1)}
    return out


def timed(fn, *args, **kwargs) -> tuple[Any, float]:
    start = time.monotonic()
    result = fn(*args, **kwargs)
    return result, time.monotonic() - start
