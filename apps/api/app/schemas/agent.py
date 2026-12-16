import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


class StartConversation(BaseModel):
    github_login: str = Field(min_length=1, max_length=64, examples=["janhaviib"])


class ConversationOut(BaseModel):
    conversation_id: uuid.UUID
    github_login: str
    model: str
    remembered: list[str] = Field(description="Long-term facts the agent starts with")


class AgentMessageIn(BaseModel):
    message: str = Field(
        min_length=1, max_length=4000, examples=["Which backend internships fit me?"]
    )


class CitationOut(BaseModel):
    kind: Literal["job", "evidence"]
    id: str
    verified: bool = Field(description="A tool returned this ID in this conversation")


class ToolCallOut(BaseModel):
    name: str
    input: dict[str, Any]
    is_error: bool
    ms: int


class AgentReply(BaseModel):
    reply: str
    stop: Literal["answered", "step_limit", "refused", "max_tokens"]
    citations: list[CitationOut]
    unverified_citations: int
    tool_calls: list[ToolCallOut]
    steps: int = Field(description="Model calls made for this message")
    models: list[str]
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int


class TranscriptEntry(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    tool_calls: list[str] = Field(default_factory=list)


class TranscriptOut(BaseModel):
    conversation_id: uuid.UUID
    github_login: str
    entries: list[TranscriptEntry]
    input_tokens: int
    output_tokens: int
