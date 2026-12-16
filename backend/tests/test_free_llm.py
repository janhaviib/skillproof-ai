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
from app.integrations.llm.base import LLMError
from app.integrations.llm.openai_compat import (
    OpenAICompatChat,
    OpenAICompatClient,
    OpenAICompatLLM,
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


def test_groq_is_the_free_default_and_shrinks_the_code_budget() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (s.llm_provider, s.llm_model) == ("groq", "openai/gpt-oss-120b")
    assert s.llm_base_url == "https://api.groq.com/openai/v1"
    assert s.agent_model == s.llm_model and s.analysis_max_total_bytes == 16_000
    claude = Settings(_env_file=None, llm_provider="anthropic")  # type: ignore[call-arg]
    assert claude.llm_model == "claude-opus-5-5" and claude.analysis_max_total_bytes == 150_000
    custom = Settings(_env_file=None, analysis_max_total_bytes=20_000)  # type: ignore[call-arg]
    assert custom.analysis_max_total_bytes == 20_000  # an explicit value wins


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
        (httpx.Response(413, json={"error": {"message": "Request too large"}}), "ANALYSIS_MAX"),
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
