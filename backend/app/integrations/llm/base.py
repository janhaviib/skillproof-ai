"""Provider-neutral LLM interface. The rest of the app depends on this, never on a vendor SDK.

Adding another provider means one new class with `extract()`; nothing else changes.
"""

from dataclasses import dataclass
from typing import Protocol, TypeVar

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


class LLMClient(Protocol):
    model: str

    def extract(self, *, system: str, user: str, schema: type[T]) -> LLMResult[T]:
        """Return output validated against `schema` (a Pydantic model)."""
        ...
