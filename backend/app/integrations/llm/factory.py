"""Build the configured LLM client. The only place that knows which provider is in use."""

from app.core.config import get_settings
from app.integrations.llm.base import LLMClient


def get_llm() -> LLMClient:
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        from app.integrations.llm.anthropic_client import AnthropicLLM

        return AnthropicLLM(settings.llm_model, settings.llm_effort, settings.llm_max_tokens)
    raise ValueError(f"unknown LLM provider: {settings.llm_provider}")
