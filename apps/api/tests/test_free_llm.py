"""Free providers (Groq, Ollama, any OpenAI-compatible server) through one adapter.

The server is faked with httpx.MockTransport. The quirks tested here were found against a
real local server (llama-cpp-python): null assistant content rejected, json_schema rejected,
validation errors reported as HTTP 500.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder
from app.core.config import Settings
from app.integrations.llm import factory
from app.integrations.llm.base import LLMError, LLMInvalidOutput, LLMTruncated
from app.integrations.llm.openai_compat import (
    OMITTED_RESULT,
    SHORTENED_NOTE,
    OpenAICompatChat,
    OpenAICompatClient,
    OpenAICompatLLM,
    estimate_tokens,
    from_openai_message,
    to_openai_messages,
)
from app.modules.agent.loop import run_turn, start_conversation
from app.modules.agent.tools import TOOL_DEFINITIONS, CareerTools
from tests.test_agent import _octo
from tests.test_matching import world  # noqa: F401

Handler = Callable[[dict[str, Any]], httpx.Response]


def server(*replies: Handler | httpx.Response) -> tuple[OpenAICompatClient, list[dict], list]:
    """A fake OpenAI-compatible server answering with `replies` in order."""
    requests: list[dict[str, Any]] = []
    sleeps: list[float] = []
    queue = list(replies)

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append({"body": body, "auth": request.headers.get("authorization")})
        reply = queue.pop(0)
        return reply(body) if callable(reply) else reply

    client = OpenAICompatClient(
        "https://api.groq.com/openai/v1", "gsk-test", "groq",
        http_client=httpx.Client(transport=httpx.MockTransport(handle)), sleep=sleeps.append,
    )  # fmt: skip
    return client, requests, sleeps


def completion(content: str | None = None, tool_calls: list | None = None, finish: str = "stop"):
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return httpx.Response(
        200,
        json={
            "model": "openai/gpt-oss-120b",
            "choices": [{"message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 10},
        },
    )


def tool_call(name: str, arguments: str, call_id: str = "call_1") -> dict[str, Any]:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


# ---------- settings and factory ----------


def test_groq_is_the_free_default_and_fits_its_token_limit() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (s.llm_provider, s.llm_model) == ("groq", "openai/gpt-oss-120b")
    assert s.llm_base_url == "https://api.groq.com/openai/v1"
    assert s.agent_model == s.llm_model and s.analysis_max_total_bytes == 12_000
    assert s.llm_request_token_budget == 7_000 and s.agent_effort == "low"
    claude = Settings(_env_file=None, llm_provider="anthropic")  # type: ignore[call-arg]
    assert claude.llm_model == "claude-opus-5-5" and claude.analysis_max_total_bytes == 150_000
    assert claude.llm_request_token_budget == 0 and claude.agent_effort == "medium"
    custom = Settings(_env_file=None, analysis_max_total_bytes=20_000, agent_effort="high")  # type: ignore[call-arg]
    assert custom.analysis_max_total_bytes == 20_000  # an explicit value wins
    assert custom.agent_effort == "high"


def test_missing_groq_key_explains_where_to_get_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory, "get_settings", lambda: Settings(_env_file=None))  # type: ignore[call-arg]
    with pytest.raises(LLMError, match="console.groq.com/keys"):
        factory.get_chat_model()


# ---------- message conversion ----------


def test_history_converts_to_openai_messages() -> None:
    history = [
        {"role": "user", "content": [{"type": "text", "text": "fit?"}]},
        {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "", "signature": "s"},  # Claude-only: dropped
            {"type": "tool_use", "id": "call_1", "name": "match_jobs",
             "input": {"level": "intern"}},
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "call_1", "content": "{}", "is_error": True},
            {"type": "text", "text": "answer now"},
        ]},
    ]  # fmt: skip
    out = to_openai_messages("SYS", history)
    assert out[0] == {"role": "system", "content": "SYS"}
    assert out[1] == {"role": "user", "content": "fit?"}
    assert out[2]["content"] == ""  # not null: some servers reject null
    assert out[2]["tool_calls"][0]["function"] == {
        "name": "match_jobs", "arguments": '{"level": "intern"}',
    }  # fmt: skip
    assert out[3] == {"role": "tool", "tool_call_id": "call_1", "content": "ERROR: {}"}
    assert out[4] == {"role": "user", "content": "answer now"}  # after the tool messages


def test_tool_calls_convert_back_including_bad_json() -> None:
    blocks = from_openai_message(
        {"content": "Let me check.", "tool_calls": [
            tool_call("get_job", '{"job_id": "x"}', "call_a"),
            tool_call("get_job", "{not json", "call_b"),
        ]}
    )  # fmt: skip
    assert blocks[0] == {"type": "text", "text": "Let me check."}
    assert blocks[1]["input"] == {"job_id": "x"}
    assert "_invalid_json" in blocks[2]["input"]  # the tool will report it as an error


# ---------- the HTTP client ----------


def test_rate_limit_waits_as_asked_then_succeeds() -> None:
    limited = httpx.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "slow"}})
    client, requests, sleeps = server(limited, completion("ok"))
    data = client.complete({"model": "m", "messages": []})
    assert data["choices"][0]["message"]["content"] == "ok"
    assert sleeps == [7.5] and requests[0]["auth"] == "Bearer gsk-test"


def test_groq_reset_header_durations_are_understood() -> None:
    limited = httpx.Response(429, headers={"x-ratelimit-reset-tokens": "1m2.5s"})
    client, _, sleeps = server(limited, completion("ok"))
    client.complete({})
    assert sleeps == [63.0]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(401, json={"error": {"message": "Invalid API Key"}}), "console.groq.com"),
        (
            httpx.Response(413, json={"error": {"message": "Request too large"}}),
            "LLM_REQUEST_TOKEN_BUDGET",
        ),
        (httpx.Response(400, json={"error": {"message": "bad model"}}), "bad model"),
    ],
)
def test_errors_say_what_to_do(response: httpx.Response, message: str) -> None:
    client, requests, _ = server(response)
    with pytest.raises(LLMError, match=message):
        client.complete({})
    assert len(requests) == 1  # not retried


def test_validation_error_reported_as_500_is_not_retried() -> None:
    client, requests, _ = server(httpx.Response(500, text="1 validation error: response_format"))
    with pytest.raises(LLMError):
        client.complete({})
    assert len(requests) == 1


# ---------- extraction ----------


class Skills(BaseModel):
    skills: list[str]


def test_extract_uses_strict_json_schema() -> None:
    client, requests, _ = server(completion('```json\n{"skills": ["FastAPI"]}\n```'))
    result = OpenAICompatLLM(client, "openai/gpt-oss-120b").extract(
        system="s", user="u", schema=Skills
    )
    assert result.output.skills == ["FastAPI"]
    body = requests[0]["body"]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["reasoning_effort"] == "low"  # gpt-oss on Groq
    assert body["max_tokens"] <= 4096  # free tiers count max_tokens against the budget


def test_a_cut_off_answer_is_reported_at_once_not_resent() -> None:
    """Resending the same request ends the same way and, on a free tier, costs another
    minute of rate limit; the caller sends fewer files instead."""
    client, requests, _ = server(completion('{"skills": ["Fast', finish="length"))
    with pytest.raises(LLMTruncated):
        OpenAICompatLLM(client, "openai/gpt-oss-120b").extract(system="s", user="u", schema=Skills)
    assert len(requests) == 1


def test_groqs_failed_json_validation_counts_as_invalid_output() -> None:
    """Groq answers 400 "Failed to validate JSON" when strict output breaks off."""
    body = {"error": {"message": "Failed to validate JSON. Please adjust your prompt."}}
    client, requests, _ = server(httpx.Response(400, json=body))
    with pytest.raises(LLMInvalidOutput, match="could not finish valid JSON"):
        OpenAICompatLLM(client, "openai/gpt-oss-120b").extract(system="s", user="u", schema=Skills)
    assert len(requests) == 1


def test_extract_falls_back_to_json_object_when_schema_mode_is_rejected() -> None:
    rejected = httpx.Response(422, json={"detail": "response_format.type: json_schema invalid"})
    client, requests, _ = server(rejected, completion('{"skills": ["Python"]}'))
    llm = OpenAICompatLLM(client, "local")
    assert llm.extract(system="s", user="u", schema=Skills).output.skills == ["Python"]
    second = requests[1]["body"]
    assert second["response_format"] == {"type": "json_object"}
    assert '"skills"' in second["messages"][0]["content"]  # schema moved into the prompt
    assert llm.json_object_mode  # remembered for the next call


# ---------- the agent on a free provider ----------


def test_agent_runs_on_an_openai_compatible_provider(
    db: Session,
    world: HashingEmbedder,  # noqa: F811
) -> None:
    def final(body: dict[str, Any]) -> httpx.Response:
        tool_msg = body["messages"][-1]
        assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "call_1"
        top = json.loads(tool_msg["content"])["matches"][0]
        return completion(f"{top['title']} [job:{top['job_id']}]")

    client, requests, _ = server(
        # Some servers finish with "stop" even when calling a tool; treated as tool use.
        completion(None, [tool_call("match_jobs", '{"level": "intern"}')], finish="stop"),
        final,
    )
    model = OpenAICompatChat(client, "openai/gpt-oss-120b")
    candidate = _octo(db)
    conv = start_conversation(db, candidate, model.model)
    result = run_turn(db, conv, "what fits?", model, CareerTools(db, world, candidate, conv.id))

    assert result.stop == "answered" and result.citations[0].verified
    assert result.tool_calls[0]["is_error"] is False  # missing optional args got defaults
    tools = requests[0]["body"]["tools"]
    assert [t["function"]["name"] for t in tools] == [t["name"] for t in TOOL_DEFINITIONS]
    assert requests[0]["body"]["tool_choice"] == "auto"


# ---------- free-tier token budget ----------


def test_budget_lowers_max_tokens_to_the_room_left() -> None:
    """Groq counts prompt + max_tokens against 8,000 tokens a minute: asking for 4,096 answer
    tokens on top of a ~4,000-token prompt was refused ("Requested 8035")."""
    client, requests, _ = server(completion("ok"))
    client.token_budget = 7_000
    chat = OpenAICompatChat(client, "openai/gpt-oss-120b", max_tokens=16_000)
    big = "x" * 12_000  # ~4,000 tokens
    chat.chat(system="s", tools=TOOL_DEFINITIONS, messages=[{"role": "user", "content": big}])
    body = requests[0]["body"]
    assert 1024 <= body["max_tokens"] < 4096
    assert estimate_tokens(body) + body["max_tokens"] <= 7_000


def test_budget_compacts_old_tool_results_but_keeps_the_current_round() -> None:
    client, requests, _ = server(completion("done"))
    client.token_budget = 7_000
    chat = OpenAICompatChat(client, "openai/gpt-oss-120b")
    result = "r" * 6_000  # ~2,000 tokens each

    def round_(call_id: str) -> list[dict[str, Any]]:
        return [
            {"role": "assistant", "content": [
                {"type": "tool_use", "id": call_id, "name": "search_jobs", "input": {}}]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call_id, "content": result + call_id}]},
        ]  # fmt: skip

    history = [{"role": "user", "content": "find jobs"}]
    for call_id in ("a", "b", "c", "d"):
        history += round_(call_id)
    before = json.dumps(history)
    chat.chat(system="s", tools=TOOL_DEFINITIONS, messages=history)

    tool_messages = [m for m in requests[0]["body"]["messages"] if m["role"] == "tool"]
    assert tool_messages[-1]["content"] == result + "d"  # the round being answered is intact
    assert tool_messages[0]["content"] == OMITTED_RESULT  # oldest dropped first
    assert json.dumps(history) == before  # the stored history is untouched
    body = requests[0]["body"]
    assert estimate_tokens(body) + body["max_tokens"] <= 7_000


def test_an_oversized_current_round_is_shortened_not_refused() -> None:
    client, requests, _ = server(completion("done"))
    client.token_budget = 7_000
    chat = OpenAICompatChat(client, "openai/gpt-oss-120b")
    history = [
        {"role": "user", "content": "which job first?"},
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "p", "name": "get_profile", "input": {}},
            {"type": "tool_use", "id": "m", "name": "match_jobs", "input": {}}]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "p", "content": "p" * 9_000},
            {"type": "tool_result", "tool_use_id": "m", "content": "m" * 9_000}]},
    ]  # fmt: skip
    chat.chat(system="s", tools=TOOL_DEFINITIONS, messages=history)

    body = requests[0]["body"]
    assert estimate_tokens(body) + body["max_tokens"] <= 7_000
    tools = [m["content"] for m in body["messages"] if m["role"] == "tool"]
    assert all(t.endswith(SHORTENED_NOTE) for t in tools)  # both cut, the start kept
    assert tools[0].startswith("p" * 800) and tools[1].startswith("m" * 800)


def test_a_request_that_cannot_fit_is_not_sent() -> None:
    client, requests, _ = server()
    client.token_budget = 7_000
    chat = OpenAICompatChat(client, "openai/gpt-oss-120b")
    with pytest.raises(LLMError, match="new conversation"):
        chat.chat(system="s", tools=[], messages=[{"role": "user", "content": "x" * 30_000}])
    assert requests == []


def test_extraction_also_fits_the_budget() -> None:
    client, requests, _ = server(completion('{"skills": ["python"]}'))
    client.token_budget = 7_000
    OpenAICompatLLM(client, "openai/gpt-oss-120b").extract(
        system="s", user="y" * 9_000, schema=Skills
    )
    body = requests[0]["body"]
    assert estimate_tokens(body) + body["max_tokens"] <= 7_000


def test_over_the_limit_retries_once_with_groqs_own_prompt_count() -> None:
    too_large = httpx.Response(413, json={"error": {"message": (
        "Request too large for model `openai/gpt-oss-120b` on tokens per minute (TPM): "
        "Limit 8000, Requested 8035, please reduce your message size and try again."
    )}})  # fmt: skip
    client, requests, _ = server(too_large, completion("ok"))
    OpenAICompatChat(client, "openai/gpt-oss-120b").chat(
        system="s", tools=[], messages=[{"role": "user", "content": "hi"}]
    )
    assert [r["body"]["max_tokens"] for r in requests] == [4096, 8000 - (8035 - 4096) - 200]
