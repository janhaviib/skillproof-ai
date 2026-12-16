"""Career agent over HTTP: start a conversation for an analysed profile, then send messages.

A message is answered synchronously: the agent may call several tools first, so a reply can
take 10-60 seconds. The response includes every tool call and a check of every citation.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder, get_embedder
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.integrations.llm.base import ChatModel, LLMError
from app.integrations.llm.factory import get_chat_model
from app.models.agent import AgentConversation, AgentMemory
from app.models.profile import Candidate
from app.modules.agent.loop import (
    STEP_LIMIT_NOTE,
    load_history,
    memories,
    run_turn,
    start_conversation,
)
from app.modules.agent.tools import CareerTools
from app.schemas.agent import (
    AgentMessageIn,
    AgentReply,
    CitationOut,
    ConversationOut,
    StartConversation,
    ToolCallOut,
    TranscriptEntry,
    TranscriptOut,
)

router = APIRouter(prefix="/agent", tags=["agent"])


def chat_model_dependency() -> ChatModel:
    """Overridable in tests. 503 with the reason when no model is configured (e.g. no key)."""
    try:
        return get_chat_model()
    except LLMError as exc:
        raise HTTPException(503, str(exc)) from exc


def _candidate(db: Session, login: str) -> Candidate:
    candidate = db.scalar(select(Candidate).where(Candidate.github_login == login.lower()))
    if candidate is None:
        raise HTTPException(404, "profile not found; POST /api/v1/profiles/github first")
    return candidate


@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(
    body: StartConversation,
    db: Annotated[Session, Depends(get_db)],
    model: Annotated[ChatModel, Depends(chat_model_dependency)],
) -> ConversationOut:
    candidate = _candidate(db, body.github_login)
    conversation = start_conversation(db, candidate, model.model)
    return ConversationOut(
        conversation_id=conversation.id,
        github_login=candidate.github_login,
        model=conversation.model,
        remembered=memories(db, candidate.id),
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AgentReply,
    dependencies=[Depends(rate_limit("agent", "agent_messages_per_hour"))],
)
def send_message(
    conversation_id: uuid.UUID,
    body: AgentMessageIn,
    db: Annotated[Session, Depends(get_db)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    model: Annotated[ChatModel, Depends(chat_model_dependency)],
) -> AgentReply:
    conversation = db.get(AgentConversation, conversation_id)
    if conversation is None:
        raise HTTPException(404, "conversation not found")
    candidate = db.get(Candidate, conversation.candidate_id)
    assert candidate is not None  # FK with cascade
    tools = CareerTools(db, embedder, candidate, conversation.id)
    try:
        result = run_turn(db, conversation, body.message, model, tools)
    except LLMError as exc:
        db.rollback()
        raise HTTPException(503, f"the language model is unavailable: {exc}") from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "another message in this conversation is still running") from exc
    return AgentReply(
        reply=result.reply,
        stop=result.stop,  # type: ignore[arg-type]
        citations=[
            CitationOut(kind=c.kind, id=c.id, verified=c.verified) for c in result.citations
        ],  # type: ignore[arg-type]
        unverified_citations=result.unverified_citations,
        tool_calls=[ToolCallOut(**c) for c in result.tool_calls],
        steps=result.steps,
        models=result.models,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cache_read_tokens=result.cache_read_tokens,
    )


@router.get("/conversations/{conversation_id}", response_model=TranscriptOut)
def transcript(
    conversation_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]
) -> TranscriptOut:
    """The readable conversation: what the user asked and what the agent answered."""
    conversation = db.get(AgentConversation, conversation_id)
    if conversation is None:
        raise HTTPException(404, "conversation not found")
    candidate = db.get(Candidate, conversation.candidate_id)
    entries: list[TranscriptEntry] = []
    for message in load_history(db, conversation.id):
        blocks = message["content"]
        texts = [b["text"] for b in blocks if b.get("type") == "text"]
        if message["role"] == "user":
            texts = [t for t in texts if not t.startswith("<context>") and t != STEP_LIMIT_NOTE]
            if texts:
                entries.append(TranscriptEntry(role="user", text="\n\n".join(texts)))
            continue
        calls = [b["name"] for b in blocks if b.get("type") == "tool_use"]
        if entries and entries[-1].role == "assistant":  # one entry per answer
            entries[-1].tool_calls += calls
            if texts:
                entries[-1].text = "\n\n".join([entries[-1].text, *texts]).strip()
        else:
            entries.append(
                TranscriptEntry(role="assistant", text="\n\n".join(texts), tool_calls=calls)
            )
    return TranscriptOut(
        conversation_id=conversation.id,
        github_login=candidate.github_login if candidate else "",
        entries=entries,
        input_tokens=conversation.input_tokens,
        output_tokens=conversation.output_tokens,
    )


@router.get("/memories/{login}", response_model=list[str])
def list_memories(login: str, db: Annotated[Session, Depends(get_db)]) -> list[str]:
    return memories(db, _candidate(db, login).id)


@router.delete("/memories/{login}", status_code=204)
def forget(login: str, db: Annotated[Session, Depends(get_db)]) -> None:
    """Delete everything the agent remembered about this candidate."""
    candidate = _candidate(db, login)
    db.execute(delete(AgentMemory).where(AgentMemory.candidate_id == candidate.id))
    db.commit()
