"""Provider-neutral LLM interface. The rest of the app depends on this, never on a vendor SDK.

Adding another provider means one new class with `extract()`; nothing else changes.
"""

from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMUsage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    attempts: int = 1


@dataclass
class LLMResult[T: BaseModel]:
    output: T
    usage: LLMUsage


class LLMError(Exception):
    """The model call failed in a way the caller should record (not crash on)."""


class LLMRefusal(LLMError):
    pass


class LLMInvalidOutput(LLMError):
    """The model's output didn't validate against the schema, even after a retry."""


class LLMTruncated(LLMInvalidOutput):
    """The answer ran out of room before it finished. Sending the same request again ends the
    same way, so callers should send less (fewer files) instead of retrying as is."""


class LLMClient(Protocol):
    model: str

    def extract(self, *, system: str, user: str, schema: type[T]) -> LLMResult[T]:
        """Return output validated against `schema` (a Pydantic model)."""
        ...


# ---------- multi-turn chat with tools (the career agent) ----------


@dataclass
class ChatTurn:
    """One model response. `content` holds the response's content blocks as plain JSON,
    exactly as they must be sent back on the next request (thinking blocks included)."""

    content: list[dict[str, Any]]
    stop_reason: str  # end_turn | tool_use | max_tokens | refusal | ...
    usage: LLMUsage
    cache_read_tokens: int = 0
    refusal_category: str | None = None


class ChatModel(Protocol):
    model: str

    def chat(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> ChatTurn:
        """One request. `system` and `tools` must stay identical for a whole conversation."""
        ...
