"""Claude implementation of the LLM interface (official `anthropic` Python SDK).

- Structured outputs (`output_config.format` = JSON schema from our Pydantic model): the
  API constrains the response to the schema; we still validate with Pydantic, because
  "the format is right" is not the same as "the content is right".
- Bounded retries: the SDK retries transient errors (429/5xx/network) itself; we retry a
  schema-validation failure once, then give up with LLMInvalidOutput.
- Refusals are checked via stop_reason before reading content. Server-side fallbacks
  ("default") re-run a declined request on a fallback model inside the same call.
"""

import json
import logging
from typing import Any, Literal

import anthropic
from anthropic.types.beta import BetaMessage, BetaMessageParam, BetaOutputConfigParam
from pydantic import BaseModel, ValidationError

from app.integrations.llm.base import (
    ChatTurn,
    LLMError,
    LLMInvalidOutput,
    LLMRefusal,
    LLMResult,
    LLMUsage,
    T,
)

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
Effort = Literal["low", "medium", "high", "xhigh", "max"]


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic's schema, tightened for structured outputs: every object closed and every
    property required (optional fields are expressed as nullable instead)."""
    schema = model.model_json_schema()

    def tighten(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            node.pop("title", None)
            node.pop("default", None)
            for value in node.values():
                tighten(value)
        elif isinstance(node, list):
            for item in node:
                tighten(item)

    tighten(schema)
    return schema


def _create(client: anthropic.Anthropic, **params: Any) -> BetaMessage:
    """One Messages API call with server-side refusal fallbacks; SDK errors become LLMError."""
    try:
        return client.beta.messages.create(**params, betas=[FALLBACK_BETA], fallbacks="default")
    except anthropic.AuthenticationError as exc:
        raise LLMError("Anthropic API key missing or invalid (ANTHROPIC_API_KEY)") from exc
    except anthropic.RateLimitError as exc:
        raise LLMError("Anthropic rate limit still exceeded after SDK retries") from exc
    except anthropic.APIStatusError as exc:
        raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMError("could not reach the Anthropic API") from exc
    except anthropic.AnthropicError as exc:
        raise LLMError(f"Anthropic SDK error: {exc}") from exc
    except TypeError as exc:
        # The SDK raises TypeError when no credentials can be resolved at all.
        if "authentication" in str(exc).lower():
            raise LLMError(
                "no Anthropic credentials: set ANTHROPIC_API_KEY or run `ant auth login`"
            ) from exc
        raise


class AnthropicLLM:
    def __init__(
        self,
        model: str,
        effort: Effort = "low",
        max_tokens: int = 16000,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        # Credentials come from the environment: ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = client or anthropic.Anthropic()

    def extract(self, *, system: str, user: str, schema: type[T]) -> LLMResult[T]:
        usage = LLMUsage(model=self.model, attempts=0)
        output_config: BetaOutputConfigParam = {
            "effort": self.effort,
            "format": {"type": "json_schema", "schema": strict_json_schema(schema)},
        }
        messages: list[BetaMessageParam] = [{"role": "user", "content": user}]
        last_error = ""
        for _ in range(2):  # one retry on invalid output
            usage.attempts += 1
            response = _create(
                self.client,
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
            )

            usage.model = response.model  # may differ if a fallback model served the request
            usage.input_tokens += response.usage.input_tokens
            usage.output_tokens += response.usage.output_tokens

            if response.stop_reason == "refusal":
                category = response.stop_details.category if response.stop_details else None
                raise LLMRefusal(f"model declined the request (category: {category})")
            if response.stop_reason == "max_tokens":
                last_error = "output hit max_tokens before finishing"
                continue

            text = next((b.text for b in response.content if b.type == "text"), "")
            try:
                return LLMResult(output=schema.model_validate(json.loads(text)), usage=usage)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)[:500]
                logger.warning("invalid structured output, retrying", extra={"error": last_error})
        raise LLMInvalidOutput(last_error)


class AnthropicChat:
    """Tool-using chat for the career agent.

    - Adaptive thinking (the only mode on this model) with `effort` as the depth control.
      Thinking blocks come back in `content` and are replayed unchanged on later requests:
      each one is bound to the exact history before it, so the caller keeps the history
      append-only (never edits, reorders or deletes earlier messages).
    - Top-level `cache_control` caches the growing prefix (tools, system, earlier turns), so
      each step of the tool loop pays full price only for what was appended.
    - tool_choice stays "auto": forcing a tool call is rejected by this model; the system
      prompt steers tool use instead, and strict tool schemas keep the inputs valid.
    """

    def __init__(
        self,
        model: str,
        effort: Effort = "medium",
        max_tokens: int = 16000,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.client = client or anthropic.Anthropic()

    def chat(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> ChatTurn:
        response = _create(
            self.client,
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            tools=tools,
            messages=messages,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
        )
        category = None
        if response.stop_reason == "refusal" and response.stop_details:
            category = response.stop_details.category
        return ChatTurn(
            content=[b.model_dump(mode="json", exclude_none=True) for b in response.content],
            stop_reason=response.stop_reason or "end_turn",
            usage=LLMUsage(
                model=response.model,  # differs from self.model if a fallback model answered
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            ),
            cache_read_tokens=response.usage.cache_read_input_tokens or 0,
            refusal_category=category,
        )
