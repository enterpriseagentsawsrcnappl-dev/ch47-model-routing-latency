"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROUTE_", extra="ignore")

    database_url: str | None = None          # None: in-memory store (tests, local demo)
    model_provider: str = "offline"          # "offline" or "bedrock"
    bedrock_small_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    bedrock_large_model_id: str = "anthropic.claude-3-5-sonnet-20241022-v2:0"
    aws_region: str = "us-east-1"
    quality_floor: float = 60.0              # small-model answers below this score fall back to the large model
    rollback_budget_s: float = 120.0         # PRD: rule rollback must take under 2 minutes


@lru_cache
def get_settings() -> Settings:
    return Settings()
