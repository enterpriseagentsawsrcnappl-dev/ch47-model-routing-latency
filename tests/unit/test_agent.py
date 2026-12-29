import pytest

from app.agent import RouterAgent, run_benchmark
from app.llm import OfflineLarge, OfflineSmall, Tiers
from app.tools import AccessDenied

SIMPLE = "What time does check-in open at the hotel?"
COMPLEX = "I need to change my flight to Lisbon and also add a hotel for two nights, what are my options?"


def test_simple_question_is_answered_by_the_small_model(agent):
    r = agent.answer("customer-demo", SIMPLE, "r-1")
    assert r.route == "small" and r.label == "simple"


def test_complex_question_is_answered_by_the_large_model(agent):
    r = agent.answer("customer-demo", COMPLEX, "r-2")
    assert r.route == "large" and r.quality == 100.0


def test_small_model_failure_falls_back_to_large(agent, tiers):
    tiers.small.fail_rate = 1.0
    r = agent.answer("customer-demo", SIMPLE, "r-3")
    assert r.route == "fallback_large" and any(t.startswith("small:error") for t in r.trace)


def test_low_quality_small_answer_falls_back(store, settings):
    class VagueSmall(OfflineSmall):
        def call(self, question):
            return "Sorry, I am not sure about that.", 290   # fails the quality floor

    agent_ = RouterAgent(store, Tiers(VagueSmall(), OfflineLarge()), settings)
    r = agent_.answer("customer-demo", SIMPLE, "r-4")
    assert r.route == "fallback_large" and "small:failed_check" in r.trace


def test_unknown_principal_cannot_ask_the_router(agent):
    with pytest.raises(AccessDenied):
        agent.answer("nobody", SIMPLE, "r-5")


def test_benchmark_compares_routed_against_all_large(store, tiers, settings):
    result = run_benchmark(store, tiers, settings)
    assert result["items"] == 10
    assert store.list("answer_log") == []        # benchmark runs are not logged
