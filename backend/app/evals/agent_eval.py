"""Career agent: does it pick the right tools, and are its citations real?

Each scenario is one fresh conversation with one user message, run with the configured chat
model against a real profile. It checks:
- tool choice: every `must` tool was called, at least one `any_of` tool was, and no tool at
  all for `none` scenarios (greetings, off-topic requests);
- arguments: for scenarios with `args`, some call carried those values (e.g. country=India);
- citations: how many [job:...] / [evidence:...] IDs in answers no tool returned (the loop
  already flags these; this measures how often the model invents them).
Conversations and memories created by the run are deleted afterwards.
"""

import json
import statistics
import time
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder, get_embedder
from app.db.session import SessionLocal
from app.evals.search_eval import DATA
from app.integrations.llm.base import ChatModel
from app.models.agent import AgentConversation, AgentMemory, AgentMessage
from app.models.profile import Candidate
from app.modules.agent.loop import TurnResult, run_turn, start_conversation
from app.modules.agent.tools import CareerTools


def load_scenarios() -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = json.loads((DATA / "agent_scenarios.json").read_text())
    return scenarios


def score(scenario: dict[str, Any], result: TurnResult) -> dict[str, Any]:
    called = [c["name"] for c in result.tool_calls]
    if scenario.get("none"):
        tools_ok = not called
    else:
        must_ok = all(name in called for name in scenario.get("must", []))
        any_of = scenario.get("any_of")
        tools_ok = must_ok and (not any_of or any(name in called for name in any_of))
    args_ok: bool | None = None
    if scenario.get("args"):
        args_ok = any(
            all(
                str(c["input"].get(k, "")).lower() == str(v).lower()
                for k, v in scenario["args"].items()
            )
            for c in result.tool_calls
        )
    return {
        "id": scenario["id"],
        "tools_ok": tools_ok,
        "args_ok": args_ok,
        "called": called,
        "tool_errors": sum(1 for c in result.tool_calls if c["is_error"]),
        "stop": result.stop,
        "citations": len(result.citations),
        "unverified": result.unverified_citations,
        "steps": result.steps,
        "tokens": result.input_tokens + result.output_tokens,
    }


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    with_args = [r for r in rows if r["args_ok"] is not None]
    citations = sum(r["citations"] for r in rows)
    return {
        "tool-choice accuracy": sum(r["tools_ok"] for r in rows) / len(rows),
        "argument accuracy": (
            sum(bool(r["args_ok"]) for r in with_args) / len(with_args) if with_args else None
        ),
        "answered (not step limit/refusal)": sum(r["stop"] == "answered" for r in rows) / len(rows),
        "citations": citations,
        "unverified-citation rate": (
            sum(r["unverified"] for r in rows) / citations if citations else 0.0
        ),
        "tool errors": sum(r["tool_errors"] for r in rows),
        "median steps": statistics.median(r["steps"] for r in rows),
        "median tokens": statistics.median(r["tokens"] for r in rows),
        "median seconds": statistics.median(r["seconds"] for r in rows),
    }


def run_scenarios(
    db: Session, candidate: Candidate, model: ChatModel, embedder: Embedder
) -> list[dict[str, Any]]:
    rows = []
    created: list[Any] = []
    try:
        for scenario in load_scenarios():
            conversation = start_conversation(db, candidate, getattr(model, "model", "unknown"))
            created.append(conversation.id)
            tools = CareerTools(db, embedder, candidate, conversation.id)
            start = time.perf_counter()
            result = run_turn(db, conversation, scenario["message"], model, tools)
            row = score(scenario, result)
            row["seconds"] = round(time.perf_counter() - start, 1)
            rows.append(row)
            print(
                f"  {scenario['id']} {'ok ' if row['tools_ok'] else 'BAD'} "
                f"{', '.join(row['called']) or '(no tools)'}",
                flush=True,
            )
    finally:
        db.rollback()
        db.execute(delete(AgentMemory).where(AgentMemory.conversation_id.in_(created)))
        db.execute(delete(AgentMessage).where(AgentMessage.conversation_id.in_(created)))
        db.execute(delete(AgentConversation).where(AgentConversation.id.in_(created)))
        db.commit()
    return rows


def evaluate(login: str | None = None) -> dict[str, Any]:
    from app.integrations.llm.factory import get_chat_model

    model = get_chat_model()
    with SessionLocal() as db:
        stmt = select(Candidate).order_by(Candidate.created_at.desc())
        if login:
            stmt = select(Candidate).where(Candidate.github_login == login.lower())
        candidate = db.scalars(stmt).first()
        if candidate is None:
            raise SystemExit("no analysed profile: run app.analyze_cli first")
        print(f"Running {len(load_scenarios())} scenarios as {candidate.github_login}...")
        rows = run_scenarios(db, candidate, model, get_embedder())
    return {
        "scenarios": len(rows),
        "model": getattr(model, "model", "unknown"),
        "login": candidate.github_login,
        "summary": summarise(rows),
        "per_scenario": rows,
    }
