"""Model tiers. Both tiers expose the same `answer` call, so the agent logic is identical for each.

OfflineSmall and OfflineLarge are deterministic and used for tests and the demo. Their latency is a
simulated constant (base + per word); it is not a measurement of Bedrock.
BedrockTier calls Amazon Bedrock through the Converse API when ROUTE_MODEL_PROVIDER=bedrock.
"""

from __future__ import annotations

import time
from typing import Protocol

from app.config import Settings
from app.tools import facets


class Tier(Protocol):
    name: str

    def call(self, question: str) -> tuple[str, int]:
        """Returns (answer text, latency in milliseconds)."""
        ...


class OfflineTier:
    base_ms = 0
    per_word_ms = 5
    depth = 0           # how many facets (asks) the tier covers in one answer; 0 = all

    def __init__(self) -> None:
        self.fail_rate = 0.0       # fault injection for drills: probability a call raises
        self._calls = 0

    def latency_ms(self, question: str) -> int:
        return self.base_ms + self.per_word_ms * len(question.split())

    def call(self, question: str) -> tuple[str, int]:
        self._calls += 1
        if self.fail_rate >= 1.0 or (self.fail_rate > 0 and (self._calls * 7919) % 100 < self.fail_rate * 100):
            raise RuntimeError(f"{self.name} unavailable (injected)")
        parts = facets(question)
        covered = parts if self.depth == 0 else parts[: self.depth]
        text = " ".join(f"Point {i + 1}: {p.strip()} is covered in our travel guide." for i, p in enumerate(covered))
        return text, self.latency_ms(question)


class OfflineSmall(OfflineTier):
    name = "small-offline"
    base_ms = 250
    depth = 1


class OfflineLarge(OfflineTier):
    name = "large-offline"
    base_ms = 1100
    depth = 0


class BedrockTier:
    """Calls a Bedrock model. Needs AWS credentials; not used in tests."""

    def __init__(self, name: str, model_id: str, settings: Settings) -> None:
        import boto3

        self.name = name
        self._model_id = model_id
        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)

    def call(self, question: str) -> tuple[str, int]:
        start = time.monotonic()
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": f"Answer this travel question briefly: {question}"}]}],
            inferenceConfig={"maxTokens": 300, "temperature": 0},
        )
        ms = int((time.monotonic() - start) * 1000)
        return resp["output"]["message"]["content"][0]["text"].strip(), ms


class Tiers:
    def __init__(self, small: Tier, large: Tier) -> None:
        self.small = small
        self.large = large


def build_tiers(settings: Settings) -> Tiers:
    if settings.model_provider == "bedrock":
        return Tiers(BedrockTier("small", settings.bedrock_small_model_id, settings),
                     BedrockTier("large", settings.bedrock_large_model_id, settings))
    return Tiers(OfflineSmall(), OfflineLarge())
