"""PRD-CH47 acceptance criteria that run offline on the synthetic travel test set."""

import time

from app.agent import run_benchmark
from app.seed import TEST_SET
from app.tools import pointer, publish_rule, RouteRule, rollback, set_rollout


def test_p50_latency_is_at_least_40_percent_lower_than_all_large(store, tiers, settings):
    result = run_benchmark(store, tiers, settings)
    assert result["p50_reduction_pct"] >= 40.0


def test_quality_drop_is_less_than_2_points_against_all_large(store, tiers, settings):
    result = run_benchmark(store, tiers, settings)
    assert result["quality_drop_points"] < 2.0


def test_fallback_triggers_in_100_percent_of_injected_small_model_failures(agent, tiers):
    tiers.small.fail_rate = 1.0
    simple = [t["question"] for t in TEST_SET if not t["id"] in {"t08", "t09", "t10"}]
    routes = [agent.answer("customer-demo", q, f"fb-{i}").route for i, q in enumerate(simple)]
    assert routes and all(r == "fallback_large" for r in routes)


def test_rule_rollback_takes_under_2_minutes(store):
    publish_rule(store, "platform-01", RouteRule(complexity_threshold=1))
    set_rollout(store, 100)
    start = time.monotonic()
    rollback(store)
    assert time.monotonic() - start < 120
    assert pointer(store)["active_version"] == 1
