import pytest

from app.tools import (
    AccessDenied, RouteRule, authorize, bucket, check_answer, classify, effective_rule, facets,
    publish_rule, rollback, route_report, set_rollout, pointer,
)


def test_simple_question_is_routed_to_small_label():
    assert classify("What time does check-in open at the hotel?", RouteRule())[0] == "simple"


def test_several_asks_make_a_question_complex():
    label, score = classify("Can I book a flight and also keep my seat?", RouteRule())
    assert label == "complex" and score >= 2


def test_facets_split_on_and_also_and_semicolon():
    assert len(facets("Pack light and also check the visa; ask about the lounge")) == 3


def test_bucket_is_stable_and_in_range():
    assert bucket("req-1") == bucket("req-1") and 0 <= bucket("req-1") < 100


def test_check_answer_scores_covered_facets():
    assert check_answer("a and b", "Point 1: a is covered") == 50.0


def test_candidate_rule_only_applies_inside_rollout_percent(store):
    publish_rule(store, "platform-01", RouteRule(complexity_threshold=1))
    inside = [r for r in (f"r{i}" for i in range(200)) if bucket(r) < 10]
    outside = [r for r in (f"r{i}" for i in range(200)) if bucket(r) >= 10]
    assert effective_rule(store, inside[0])[0] == 2
    assert effective_rule(store, outside[0])[0] == 1


def test_rollback_drops_candidate_then_returns_previous_version(store):
    publish_rule(store, "platform-01", RouteRule())
    set_rollout(store, 100)
    assert pointer(store)["active_version"] == 2
    rollback(store)
    assert pointer(store)["active_version"] == 1


def test_authorize_denies_unknown_and_wrong_roles(store):
    with pytest.raises(AccessDenied) as e:
        authorize(store, None, {"customer"})
    assert e.value.code == "unauthenticated"
    with pytest.raises(AccessDenied) as f:
        authorize(store, "customer-demo", {"platform"})
    assert f.value.code == "forbidden"


def test_route_report_groups_logs_by_route(store):
    store.put("answer_log", {"id": "a", "route": "small", "latency_ms": 300, "quality": 100.0})
    store.put("answer_log", {"id": "b", "route": "small", "latency_ms": 310, "quality": 100.0})
    assert route_report(store)["small"]["count"] == 2
