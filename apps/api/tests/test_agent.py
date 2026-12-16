"""Career agent: the tool loop, conversation memory, long-term memory and grounding checks.

The model is a scripted fake, so these tests check our side of the contract: what we send,
what we store, how tools behave, and that the history is replayed append-only.
"""

import copy
import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder, get_embedder
from app.api.v1.agent import chat_model_dependency
from app.integrations.llm.base import ChatTurn, LLMError, LLMUsage
from app.main import app
from app.models.agent import AgentMemory, AgentMessage
from app.models.profile import Candidate
from app.modules.agent.loop import (
    REFUSAL_REPLY,
    STEP_LIMIT_NOTE,
    SYSTEM_PROMPT,
    check_citations,
    load_history,
    run_turn,
    start_conversation,
)
from app.modules.agent.tools import TOOL_DEFINITIONS, CareerTools
from tests.test_matching import world  # noqa: F401  (fixture: jobs + analysed profile "octo")

Messages = list[dict[str, Any]]
Step = Callable[[Messages], ChatTurn]


def thinking(sig: str) -> dict[str, Any]:
    return {"type": "thinking", "thinking": "", "signature": sig}


def call(name: str, tool_input: dict[str, Any], sig: str = "s") -> Step:
    def step(_: Messages) -> ChatTurn:
        block = {"type": "tool_use", "id": f"tu_{uuid.uuid4().hex[:8]}", "name": name}
        return _turn([thinking(sig), {**block, "input": tool_input}], "tool_use")

    return step


def say(text: str | Callable[[Messages], str]) -> Step:
    def step(messages: Messages) -> ChatTurn:
        body = text(messages) if callable(text) else text
        return _turn([thinking("final"), {"type": "text", "text": body}], "end_turn")

    return step


def _turn(content: Messages, stop: str, model: str = "claude-opus-5-5") -> ChatTurn:
    return ChatTurn(content=content, stop_reason=stop, usage=LLMUsage(model, 100, 20))


def last_result(messages: Messages) -> dict[str, Any]:
    block = next(b for b in messages[-1]["content"] if b.get("type") == "tool_result")
    return json.loads(block["content"])


class FakeChat:
    model = "claude-opus-5-5"

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.requests: list[dict[str, Any]] = []

    def chat(self, *, system: str, tools: Messages, messages: Messages) -> ChatTurn:
        self.requests.append(
            copy.deepcopy({"system": system, "tools": tools, "messages": messages})
        )
        if not self.steps:
            raise AssertionError("the agent made more model calls than scripted")
        return self.steps.pop(0)(messages)


def _octo(db: Session) -> Candidate:
    return db.scalars(select(Candidate).where(Candidate.github_login == "octo")).one()


def _run(db: Session, embedder: HashingEmbedder, model: FakeChat, text: str, conv=None, **kw):
    candidate = _octo(db)
    conv = conv or start_conversation(db, candidate, model.model)
    tools = CareerTools(db, embedder, candidate, conv.id)
    return conv, run_turn(db, conv, text, model, tools, today="2026-12-16", **kw)


# ---------- the loop ----------


def test_tool_loop_answers_with_verified_citations(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    def answer(messages: Messages) -> str:
        top = last_result(messages)["matches"][0]
        return f"Best fit: {top['title']} [job:{top['job_id']}]. Also [job:{uuid.uuid4()}]."

    model = FakeChat(
        call("get_profile", {}, sig="t1"),
        call("match_jobs", {"level": "intern", "query": None, "country": None, "limit": 3}),
        say(answer),
    )
    conv, result = _run(db, world, model, "Which internships fit me?")

    assert result.stop == "answered" and result.steps == 3
    assert [c["name"] for c in result.tool_calls] == ["get_profile", "match_jobs"]
    assert not any(c["is_error"] for c in result.tool_calls)
    assert "Backend Engineer Intern" in result.reply
    assert [c.verified for c in result.citations] == [True, False]  # the made-up ID is caught
    assert result.unverified_citations == 1
    assert result.input_tokens == 300 and result.models == ["claude-opus-5-5"]

    # Every request carries the same system prompt and tools (never rebuilt mid-conversation)
    # and extends the previous one: the history is append-only.
    reqs = model.requests
    assert all(r["system"] == SYSTEM_PROMPT and r["tools"] == TOOL_DEFINITIONS for r in reqs)
    for before, after in zip(reqs, reqs[1:], strict=False):
        assert after["messages"][: len(before["messages"])] == before["messages"]
    # The thinking block from step 1 is replayed unchanged on step 2.
    assert reqs[1]["messages"][1]["content"][0] == thinking("t1")
    # The first message carries the date and memory context, then the question.
    first = reqs[0]["messages"][0]["content"]
    assert "Candidate GitHub login: octo" in first[0]["text"] and "2026-12-16" in first[0]["text"]
    assert first[-1]["text"] == "Which internships fit me?"

    stored = load_history(db, conv.id)
    assert len(stored) == 6  # user, (assistant, results) x2, assistant
    assert stored == reqs[-1]["messages"] + [
        {"role": "assistant", "content": stored[-1]["content"]}
    ]


def test_next_message_replays_the_stored_history(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    conv, _ = _run(db, world, FakeChat(call("get_profile", {}), say("You know Python.")), "hi")
    before = load_history(db, conv.id)
    model = FakeChat(say("Sure."))
    _, result = _run(db, world, model, "and FastAPI?", conv=conv)
    assert model.requests[0]["messages"][: len(before)] == before
    assert model.requests[0]["messages"][-1] == {
        "role": "user",
        "content": [{"type": "text", "text": "and FastAPI?"}],
    }  # fmt: skip  (no second context block)
    assert result.reply == "Sure."


def test_citations_may_reference_earlier_turns(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    conv, first = _run(
        db, world,
        FakeChat(call("search_jobs", {"query": "backend intern", "country": None,
                                      "work_mode": None, "limit": 3}),
                 say(lambda m: f"[job:{last_result(m)['results'][0]['job_id']}]")),
        "find backend internships",
    )  # fmt: skip
    cited = first.citations[0].id
    _, second = _run(db, world, FakeChat(say(f"That one: [job:{cited}]")), "the first?", conv=conv)
    assert second.citations[0].verified


def test_evidence_ids_come_from_the_profile(db: Session, world: HashingEmbedder) -> None:  # noqa: F811
    def answer(messages: Messages) -> str:
        skill = last_result(messages)["skills"][0]
        return f"{skill['name']} [evidence:{skill['evidence'][0]['evidence_id']}]"

    _, result = _run(db, world, FakeChat(call("get_profile", {}), say(answer)), "my skills?")
    assert result.citations and result.citations[0].kind == "evidence"
    assert result.citations[0].verified


def test_check_citations_dedupes_and_normalises_case() -> None:
    jid = str(uuid.uuid4())
    found = check_citations(f"[job:{jid.upper()}] and [job:{jid}]", {jid})
    assert len(found) == 1 and found[0].verified


# ---------- tools ----------


def test_tool_schemas_are_strict() -> None:
    for tool in TOOL_DEFINITIONS:
        schema = tool["input_schema"]
        assert tool["strict"] and schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])


def test_bad_tool_input_comes_back_as_a_readable_error(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    model = FakeChat(
        call("get_job", {"job_id": "not-a-uuid"}),
        call("get_job", {"job_id": str(uuid.uuid4())}),
        call("delete_everything", {}),
        say("Sorry, I couldn't find that job."),
    )
    _, result = _run(db, world, model, "tell me about that job")
    assert [c["is_error"] for c in result.tool_calls] == [True, True, True]
    errors = [
        b for r in model.requests[1:] for b in r["messages"][-1]["content"]
        if b.get("type") == "tool_result"
    ]  # fmt: skip
    assert all(b["is_error"] for b in errors)
    assert "job_id returned by another tool" in errors[0]["content"]
    assert "unknown tool" in errors[2]["content"]
    assert result.stop == "answered"


def test_get_job_shows_what_the_candidate_has_and_lacks(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    candidate = _octo(db)
    tools = CareerTools(db, world, candidate)
    hits = json.loads(tools.run("search_jobs", {"query": "machine learning", "country": None,
                                                "work_mode": None, "limit": 1})[0])  # fmt: skip
    detail = json.loads(tools.run("get_job", {"job_id": hits["results"][0]["job_id"]})[0])
    assert detail["title"] == "Machine Learning Intern"
    assert {s["skill"] for s in detail["candidate_has"]} >= {"Python"}
    assert {s["skill"] for s in detail["candidate_lacks"]} >= {"PyTorch", "Kubernetes"}


# ---------- memory ----------


def test_remembered_facts_open_the_next_conversation(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    fact = "Wants remote backend internships in India"
    _run(db, world, FakeChat(call("remember", {"fact": fact}), say("Noted.")), "I want remote")
    duplicate = CareerTools(db, world, _octo(db)).run("remember", {"fact": fact.lower()})
    assert json.loads(duplicate[0])["saved"] is False
    assert db.scalars(select(AgentMemory.fact)).all() == [fact]

    model = FakeChat(say("Hello again."))
    _run(db, world, model, "hi")  # a new conversation
    assert f"- {fact}" in model.requests[0]["messages"][0]["content"][0]["text"]


# ---------- limits and failures ----------


def test_step_limit_asks_for_an_answer_then_stops(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    profile = call("get_profile", {})
    model = FakeChat(profile, profile, profile)
    conv, result = _run(db, world, model, "everything", max_steps=2)
    assert result.stop == "step_limit" and result.steps == 3
    second_results = model.requests[2]["messages"][-1]["content"]
    assert second_results[-1] == {"type": "text", "text": STEP_LIMIT_NOTE}
    assert "tool-call limit" in result.reply
    # The last tool call got a result, so the stored history is still valid to replay.
    stored = load_history(db, conv.id)
    assert stored[-2]["content"][0]["type"] == "tool_result"


def test_refusal_is_replaced_not_replayed(db: Session, world: HashingEmbedder) -> None:  # noqa: F811
    def refuse(_: Messages) -> ChatTurn:
        return _turn([{"type": "text", "text": "partial"}], "refusal")

    conv, result = _run(db, world, FakeChat(refuse), "something bad")
    assert result.stop == "refused" and result.reply == REFUSAL_REPLY
    assert load_history(db, conv.id)[-1]["content"] == [{"type": "text", "text": REFUSAL_REPLY}]


def test_failed_call_keeps_a_valid_history_and_the_next_turn_repairs_it(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    def down(_: Messages) -> ChatTurn:
        raise LLMError("could not reach the Anthropic API")

    model = FakeChat(call("get_profile", {}), down)
    candidate = _octo(db)
    conv = start_conversation(db, candidate, model.model)
    with pytest.raises(LLMError):
        run_turn(db, conv, "hi", model, CareerTools(db, world, candidate, conv.id))
    stored = load_history(db, conv.id)
    assert [m["role"] for m in stored] == ["user", "assistant"]  # results never saved

    retry = FakeChat(say("Back."))
    _, result = _run(db, world, retry, "hello?", conv=conv)
    sent = retry.requests[0]["messages"][-1]["content"]
    assert sent[0]["type"] == "tool_result" and sent[0]["is_error"]  # orphan call answered
    assert sent[-1] == {"type": "text", "text": "hello?"}
    assert result.reply == "Back."
    seqs = db.scalars(select(AgentMessage.seq).where(AgentMessage.conversation_id == conv.id))
    assert list(seqs) == [0, 1, 2, 3]


# ---------- HTTP ----------


def test_agent_api(db: Session, world: HashingEmbedder) -> None:  # noqa: F811
    model = FakeChat(call("get_profile", {}), say("You show Python and FastAPI."))
    app.dependency_overrides[chat_model_dependency] = lambda: model
    app.dependency_overrides[get_embedder] = lambda: world
    try:
        client = TestClient(app)
        assert (
            client.post("/api/v1/agent/conversations", json={"github_login": "nobody"}).status_code
            == 404
        )
        conv = client.post("/api/v1/agent/conversations", json={"github_login": "Octo"})
        assert conv.status_code == 201 and conv.json()["remembered"] == []
        cid = conv.json()["conversation_id"]

        reply = client.post(
            f"/api/v1/agent/conversations/{cid}/messages", json={"message": "skills?"}
        )
        assert reply.status_code == 200
        body = reply.json()
        assert body["reply"] == "You show Python and FastAPI."
        assert [c["name"] for c in body["tool_calls"]] == ["get_profile"]

        transcript = client.get(f"/api/v1/agent/conversations/{cid}").json()
        assert [(e["role"], e["text"]) for e in transcript["entries"]] == [
            ("user", "skills?"), ("assistant", "You show Python and FastAPI."),
        ]  # fmt: skip
        assert transcript["entries"][1]["tool_calls"] == ["get_profile"]

        def down(_: Messages) -> ChatTurn:
            raise LLMError("no Anthropic credentials")

        model.steps = [down]
        failed = client.post(f"/api/v1/agent/conversations/{cid}/messages", json={"message": "x"})
        assert failed.status_code == 503 and "credentials" in failed.json()["detail"]

        assert client.get("/api/v1/agent/memories/octo").json() == []
        assert client.delete("/api/v1/agent/memories/octo").status_code == 204
    finally:
        app.dependency_overrides.clear()


# ---------- the real SDK, with HTTP mocked ----------


def test_anthropic_chat_request_and_replay_round_trip() -> None:
    """The real SDK builds the request (no network): checks every parameter we send and
    that a stored turn goes back to the API exactly as the API returned it."""
    import anthropic
    import httpx2 as httpx

    from app.integrations.llm.anthropic_client import AnthropicChat

    sent: list[dict[str, Any]] = []
    response = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "sig-abc"},
            {"type": "text", "text": "Let me look."},
            {"type": "tool_use", "id": "toolu_1", "name": "get_profile", "input": {}},
        ],
        "stop_reason": "tool_use", "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 7, "cache_read_input_tokens": 5},
    }  # fmt: skip

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        return httpx.Response(200, json=response)

    client = anthropic.Anthropic(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    chat = AnthropicChat("claude-opus-5-5", "medium", 4000, client=client)
    first = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
    turn = chat.chat(system=SYSTEM_PROMPT, tools=TOOL_DEFINITIONS, messages=first)

    body = sent[0]["body"]
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"] == {"effort": "medium"}
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent[0]["headers"]["anthropic-beta"]
    assert "tool_choice" not in body  # forcing a tool call is rejected by this model
    assert body["tools"][0]["strict"] is True
    assert turn.stop_reason == "tool_use" and turn.cache_read_tokens == 5
    assert turn.content == response["content"]  # stored exactly as returned

    replay = [
        *first,
        {"role": "assistant", "content": turn.content},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}
        ]},
    ]  # fmt: skip
    chat.chat(system=SYSTEM_PROMPT, tools=TOOL_DEFINITIONS, messages=replay)
    assert sent[1]["body"]["messages"][1]["content"] == response["content"]
    assert sent[1]["body"]["system"] == body["system"] and sent[1]["body"]["tools"] == body["tools"]
