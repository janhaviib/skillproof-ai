"""Free LLM providers through the OpenAI-compatible Chat Completions API.

One adapter serves several providers, because they all speak the same wire format:
- Groq (default): free tier, no card. Limits on the free tier (per model): about 30
  requests/minute, 1,000 requests/day and 8,000 tokens/minute. A whole request counts against
  the per-minute token budget at once, so requests here are kept small.
- Ollama: models running on your own computer. Free and unlimited, as fast as your hardware.
- Any other server with the same API (llama.cpp, vLLM, LM Studio): set LLM_BASE_URL.

It implements the same two interfaces as the Claude client:
- `extract()`: structured output against a JSON schema (`response_format: json_schema`),
  validated with Pydantic and retried once.
- `chat()`: tool calling for the career agent. The agent stores its history in one
  provider-neutral shape (text / tool_use / tool_result blocks); this adapter converts it to
  and from OpenAI messages. Claude-only blocks (thinking) are left out when sending, so a
  conversation can even continue on another provider.

Rate limits: a 429 is retried after the wait the server asks for (Retry-After), up to about a
minute, which is how long the free tier's per-minute windows take to refill.
"""

import json
import logging
import re
import time
import uuid
from typing import Any

import httpx
from pydantic import ValidationError

from app.integrations.llm.anthropic_client import strict_json_schema
from app.integrations.llm.base import (
    ChatTurn,
    LLMError,
    LLMInvalidOutput,
    LLMRefusal,
    LLMResult,
    LLMTruncated,
    LLMUsage,
    T,
)

logger = logging.getLogger(__name__)

MAX_RETRIES = 4
MAX_WAIT_SECONDS = 65.0
# Free tiers count max_tokens against the per-minute budget, so ask only for what's needed.
MAX_OUTPUT_TOKENS = 4096
# With a token budget, the least answer room worth sending a request for.
MIN_ANSWER_TOKENS = 1024
# A conservative tokens-from-characters estimate (English and JSON run ~3.5-4 characters per
# token; erring low on characters per token keeps requests under the provider's limit).
CHARS_PER_TOKEN = 3.0
OMITTED_RESULT = "[omitted to fit the free tier's token limit: this result was shown earlier]"
SHORTENED_NOTE = (
    "\n[cut short to fit the free tier's token limit; ask for fewer results to see all]"
)
MIN_KEPT_CHARS = 800


def estimate_tokens(payload: dict[str, Any]) -> int:
    """Rough prompt size of a request: messages and tools, without the answer."""
    counted = {k: payload[k] for k in ("messages", "tools", "response_format") if k in payload}
    text = json.dumps(counted, ensure_ascii=False)
    return int(len(text) / CHARS_PER_TOKEN) + 8 * len(payload.get("messages", []))


_FINISH_TO_STOP = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "length": "max_tokens",
    "content_filter": "refusal",
}
_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")
_DURATION = re.compile(r"(?:(\d+(?:\.\d+)?)m)?(\d+(?:\.\d+)?)(ms|s)?$")


def _wait_seconds(response: httpx.Response, attempt: int) -> float:
    """How long the server asks us to wait: Retry-After, or Groq's reset headers."""
    for header in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        value = response.headers.get(header)
        if not value:
            continue
        match = _DURATION.match(value.strip())
        if match:
            minutes, amount, unit = match.groups()
            seconds = float(amount) / (1000 if unit == "ms" else 1) + 60 * float(minutes or 0)
            return min(MAX_WAIT_SECONDS, seconds + 0.5)
    return min(MAX_WAIT_SECONDS, 2.0 * 2**attempt)


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
        error = body.get("error", body)
        return str(error.get("message", error) if isinstance(error, dict) else error)[:400]
    except ValueError:
        return response.text[:400]


class OpenAICompatClient:
    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        provider: str = "openai_compatible",
        timeout: float = 120.0,
        http_client: httpx.Client | None = None,
        sleep: Any = time.sleep,
        token_budget: int = 0,
    ) -> None:
        if not base_url:
            raise LLMError("LLM_BASE_URL is not set for the OpenAI-compatible provider")
        self.base_url = base_url.rstrip("/")
        self.provider = provider
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.http = http_client or httpx.Client(timeout=timeout)
        self.headers = headers
        self.sleep = sleep
        # Most tokens one request may use, prompt plus answer room (0: no limit). Groq's free
        # tier counts both against 8,000 tokens per minute, so a request asking for 4,096
        # answer tokens on top of a 4,000-token prompt is refused outright.
        self.token_budget = token_budget

    def fit_to_budget(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Lower max_tokens so prompt + answer room fits the budget."""
        if not self.token_budget:
            return payload
        room = self.token_budget - estimate_tokens(payload)
        if room < MIN_ANSWER_TOKENS:
            raise LLMError(
                f"request too large for the {self.provider} token budget "
                f"(~{estimate_tokens(payload)} prompt tokens, LLM_REQUEST_TOKEN_BUDGET="
                f"{self.token_budget}): start a new conversation, or for analysis lower "
                "ANALYSIS_MAX_TOTAL_BYTES"
            )
        return {**payload, "max_tokens": min(payload.get("max_tokens", room), room)}

    def complete(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        payload = self.fit_to_budget(payload)
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self.http.post(url, json=payload, headers=self.headers)
            except httpx.TransportError as exc:
                if attempt == MAX_RETRIES:
                    hint = " Is Ollama running?" if self.provider == "ollama" else ""
                    raise LLMError(f"could not reach {self.base_url}.{hint}") from exc
                self.sleep(min(MAX_WAIT_SECONDS, 2.0 * 2**attempt))
                continue

            if response.status_code == 200:
                data: dict[str, Any] = response.json()
                return data
            message = _error_message(response)
            if response.status_code in (401, 403):
                where = (
                    " (free key: https://console.groq.com/keys)" if self.provider == "groq" else ""
                )
                raise LLMError(f"API key missing or invalid: set LLM_API_KEY in .env{where}")
            if response.status_code == 413 or "too large" in message.lower():
                retry = _shrunk_to_limit(payload, message)
                if retry is not None and attempt < MAX_RETRIES:
                    logger.warning(
                        "request over the token limit, retrying with less answer room",
                        extra={"max_tokens": retry["max_tokens"]},
                    )
                    payload = retry
                    continue
                raise LLMError(
                    "request too large for this provider's per-minute token limit: lower "
                    "LLM_REQUEST_TOKEN_BUDGET, start a new conversation, or for analysis lower "
                    f"ANALYSIS_MAX_TOTAL_BYTES ({message})"
                )
            if response.status_code == 400 and "failed to validate json" in message.lower():
                # Groq's strict JSON mode: the answer broke off or left the schema. The same
                # request fails the same way; the caller can send less.
                raise LLMInvalidOutput(f"{self.provider} could not finish valid JSON: {message}")
            invalid_request = "validation error" in message.lower() or response.status_code in (
                400,
                404,
                422,
            )
            if response.status_code >= 500 and not invalid_request and attempt >= 2:
                raise LLMError(f"{self.provider} server error {response.status_code}: {message}")
            if (response.status_code == 429 or response.status_code >= 500) and not invalid_request:
                if attempt == MAX_RETRIES:
                    raise LLMError(f"{self.provider} still busy or rate-limited: {message}")
                wait = _wait_seconds(response, attempt)
                logger.warning(
                    "LLM rate-limited or busy, waiting",
                    extra={"status": response.status_code, "wait_s": round(wait, 1)},
                )
                self.sleep(wait)
                continue
            raise LLMError(f"{self.provider} API error {response.status_code}: {message}")
        raise LLMError("unreachable")  # pragma: no cover


_LIMIT = re.compile(r"Limit (\d+), Requested (\d+)")


def _shrunk_to_limit(payload: dict[str, Any], message: str) -> dict[str, Any] | None:
    """Groq says "Limit 8000, Requested 8035" when prompt + max_tokens is over the per-minute
    limit. Its own prompt count is then Requested - max_tokens: ask for the room that's left
    (with a small margin), or None if that's too little to be worth a request."""
    match = _LIMIT.search(message)
    if not match or "max_tokens" not in payload:
        return None
    limit, requested = int(match[1]), int(match[2])
    prompt = requested - payload["max_tokens"]
    room = limit - prompt - 200
    if room < MIN_ANSWER_TOKENS or room >= payload["max_tokens"]:
        return None
    return {**payload, "max_tokens": room}


def _usage(data: dict[str, Any], model: str) -> tuple[LLMUsage, int]:
    usage = data.get("usage") or {}
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    return (
        LLMUsage(
            model=data.get("model") or model,
            input_tokens=usage.get("prompt_tokens") or 0,
            output_tokens=usage.get("completion_tokens") or 0,
        ),
        cached,
    )


def _reasoning_effort(provider: str, model: str, effort: str) -> dict[str, Any]:
    """gpt-oss models on Groq accept reasoning_effort; other servers may reject the field."""
    if provider == "groq" and "gpt-oss" in model:
        return {"reasoning_effort": {"xhigh": "high", "max": "high"}.get(effort, effort)}
    return {}


class OpenAICompatLLM:
    """Structured extraction (same interface as AnthropicLLM).

    Uses `response_format: json_schema` (constrained to the schema on Groq). Some servers
    (older Ollama, llama-cpp-python) only offer `json_object`; when one rejects json_schema,
    this switches once to json_object with the schema written into the instructions. Either
    way the output is validated with Pydantic, so a looser mode can't let bad data through.
    """

    def __init__(
        self, client: OpenAICompatClient, model: str, effort: str = "low", max_tokens: int = 4096
    ) -> None:
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = min(max_tokens, MAX_OUTPUT_TOKENS)
        self.json_object_mode = False  # set when the server rejects json_schema

    def extract(self, *, system: str, user: str, schema: type[T]) -> LLMResult[T]:
        usage = LLMUsage(model=self.model, attempts=0)
        json_schema = strict_json_schema(schema)
        last_error = ""
        for _ in range(2):  # one retry on invalid output
            usage.attempts += 1
            try:
                data = self.client.complete(
                    self._payload(system, user, schema.__name__, json_schema)
                )
            except LLMError as exc:
                if self.json_object_mode or "json_schema" not in str(exc):
                    raise
                logger.warning("server rejects json_schema; using json_object mode")
                self.json_object_mode = True
                data = self.client.complete(
                    self._payload(system, user, schema.__name__, json_schema)
                )
            turn_usage, _ = _usage(data, self.model)
            usage.model = turn_usage.model
            usage.input_tokens += turn_usage.input_tokens
            usage.output_tokens += turn_usage.output_tokens
            choice = (data.get("choices") or [{}])[0]
            finish = choice.get("finish_reason")
            if finish == "content_filter":
                raise LLMRefusal("model declined the request (content filter)")
            if finish == "length":
                raise LLMTruncated("output hit max_tokens before finishing")
            text = _FENCE.sub("", (choice.get("message") or {}).get("content") or "")
            try:
                return LLMResult(output=schema.model_validate(json.loads(text)), usage=usage)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)[:500]
                logger.warning("invalid structured output, retrying", extra={"error": last_error})
        raise LLMInvalidOutput(last_error)

    def _payload(
        self, system: str, user: str, name: str, json_schema: dict[str, Any]
    ) -> dict[str, Any]:
        if self.json_object_mode:
            system = (
                f"{system}\n\nAnswer with one JSON object only, no other text, matching this "
                f"JSON schema:\n{json.dumps(json_schema)}"
            )
            response_format: dict[str, Any] = {"type": "json_object"}
        else:
            response_format = {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": json_schema},
            }
        return {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": response_format,
            **_reasoning_effort(self.client.provider, self.model, self.effort),
        }


# ---------- chat with tools ----------


def to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t["input_schema"],
            },
        }
        for t in tools
    ]


def to_openai_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Provider-neutral blocks -> OpenAI messages. Tool results become `tool` messages, which
    must directly follow the assistant message that called them."""
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for message in messages:
        content = message["content"]
        if isinstance(content, str):
            out.append({"role": message["role"], "content": content})
            continue
        texts = [b["text"] for b in content if b.get("type") == "text"]
        if message["role"] == "assistant":
            calls = [
                {
                    "id": b["id"],
                    "type": "function",
                    "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})},
                }
                for b in content
                if b.get("type") == "tool_use"
            ]
            # "" rather than null: some servers reject null content next to tool calls.
            entry: dict[str, Any] = {"role": "assistant", "content": "\n\n".join(texts)}
            if calls:
                entry["tool_calls"] = calls
            out.append(entry)
            continue
        for b in content:
            if b.get("type") == "tool_result":
                result = b.get("content")
                text = result if isinstance(result, str) else json.dumps(result)
                if b.get("is_error"):
                    text = f"ERROR: {text}"
                out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": text})
        if texts:
            out.append({"role": "user", "content": "\n\n".join(texts)})
    return out


def from_openai_message(message: dict[str, Any]) -> list[dict[str, Any]]:
    """OpenAI assistant message -> provider-neutral blocks (text, then tool calls)."""
    blocks: list[dict[str, Any]] = []
    if message.get("content"):
        blocks.append({"type": "text", "text": message["content"]})
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        raw = function.get("arguments") or "{}"
        try:
            arguments = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            arguments = {"_invalid_json": raw[:500]}  # the tool reports it as an error
        if not isinstance(arguments, dict):
            arguments = {"_invalid_json": str(raw)[:500]}
        blocks.append(
            {
                "type": "tool_use",
                "id": call.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                "name": function.get("name", ""),
                "input": arguments,
            }
        )
    return blocks


def compact_tool_results(payload: dict[str, Any], fits: Any) -> dict[str, Any]:
    """Replace older tool results with a short note, oldest first, until `fits(payload)`.

    Only the copy sent to the model changes: the stored conversation and the citation checks
    keep every result. Results after the last assistant message (the round the model is
    answering now) are never removed; if they alone are too large, the longest are shortened.
    """
    messages = [dict(m) for m in payload["messages"]]
    last_assistant = max(
        (i for i, m in enumerate(messages) if m["role"] == "assistant"), default=-1
    )
    older = [
        i
        for i, m in enumerate(messages[:last_assistant])
        if m["role"] == "tool" and m["content"] != OMITTED_RESULT
    ]
    compacted = {**payload, "messages": messages}
    for i in older:
        if fits(compacted):
            break
        messages[i]["content"] = OMITTED_RESULT
    # Last resort: one round's results alone are too large (say a full profile plus 15 matches).
    # Shorten the largest current results, keeping their start, rather than refuse to answer.
    current = [i for i, m in enumerate(messages) if i > last_assistant and m["role"] == "tool"]
    while not fits(compacted):
        longest = max(current, key=lambda i: len(messages[i]["content"]), default=None)
        if longest is None:
            break
        text = messages[longest]["content"]
        body = text.removesuffix(SHORTENED_NOTE)
        if len(body) <= MIN_KEPT_CHARS:
            break
        messages[longest]["content"] = (
            body[: max(MIN_KEPT_CHARS, len(body) * 3 // 4)] + SHORTENED_NOTE
        )
    return compacted


class OpenAICompatChat:
    """Tool-using chat for the career agent (same interface as AnthropicChat)."""

    def __init__(
        self, client: OpenAICompatClient, model: str, effort: str = "medium", max_tokens: int = 4096
    ) -> None:
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = min(max_tokens, MAX_OUTPUT_TOKENS)

    def chat(
        self, *, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]
    ) -> ChatTurn:
        payload = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": to_openai_messages(system, messages),
            "tools": to_openai_tools(tools),
            "tool_choice": "auto",
            **_reasoning_effort(self.client.provider, self.model, self.effort),
        }
        budget = self.client.token_budget
        if budget:
            # Leave room for a useful answer: up to 2x the minimum, never more than asked.
            want = min(self.max_tokens, 2 * MIN_ANSWER_TOKENS)
            payload = compact_tool_results(payload, lambda p: estimate_tokens(p) + want <= budget)
        data = self.client.complete(payload)
        choice = (data.get("choices") or [{}])[0]
        content = from_openai_message(choice.get("message") or {})
        stop = _FINISH_TO_STOP.get(choice.get("finish_reason") or "stop", "end_turn")
        if any(b["type"] == "tool_use" for b in content) and stop == "end_turn":
            stop = "tool_use"  # some servers say "stop" even when they called a tool
        usage, cached = _usage(data, self.model)
        return ChatTurn(content=content, stop_reason=stop, usage=usage, cache_read_tokens=cached)
