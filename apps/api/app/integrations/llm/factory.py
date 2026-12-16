"""Build the configured LLM clients. The only place that knows which provider is in use."""

from app.core.config import Settings, get_settings
from app.integrations.llm.base import ChatModel, LLMClient, LLMError
from app.integrations.llm.openai_compat import OpenAICompatChat, OpenAICompatClient, OpenAICompatLLM


def _compat_client(settings: Settings) -> OpenAICompatClient:
    if settings.llm_provider == "groq" and not settings.llm_api_key:
        raise LLMError(
            "no Groq API key: create a free one at https://console.groq.com/keys and put "
            "LLM_API_KEY=... in the repo-root .env (or set LLM_PROVIDER=ollama to run a "
            "model on your own computer)"
        )
    return OpenAICompatClient(
        settings.llm_base_url,
        settings.llm_api_key,
        settings.llm_provider,
        token_budget=settings.llm_request_token_budget,
    )


def get_llm() -> LLMClient:
    """Raises LLMError when the provider can't be used (e.g. no key); callers fall back to
    rules-only analysis."""
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        from app.integrations.llm.anthropic_client import AnthropicLLM

        return AnthropicLLM(settings.llm_model, settings.llm_effort, settings.llm_max_tokens)
    return OpenAICompatLLM(
        _compat_client(settings), settings.llm_model, settings.llm_effort, settings.llm_max_tokens
    )


def get_chat_model() -> ChatModel:
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        from app.integrations.llm.anthropic_client import AnthropicChat

        return AnthropicChat(settings.agent_model, settings.agent_effort, settings.agent_max_tokens)
    return OpenAICompatChat(
        _compat_client(settings),
        settings.agent_model,
        settings.agent_effort,
        settings.agent_max_tokens,
    )
