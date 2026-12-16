"""Chat with the career agent in the terminal.

Usage:
    uv run python -m app.agent_cli janhaviib                    # new conversation
    uv run python -m app.agent_cli janhaviib --conversation ID  # continue one

Needs an LLM: by default Groq's free tier (LLM_API_KEY in .env, free key at
https://console.groq.com/keys), or LLM_PROVIDER=ollama, or LLM_PROVIDER=anthropic.
The profile must be analysed first (app.analyze_cli). Type 'quit' or press Ctrl+C to stop.
"""

import argparse
import uuid

from sqlalchemy import select

from app.ai.embeddings.embedder import get_embedder
from app.core.logging import configure_logging
from app.db.errors import friendly_db_errors
from app.db.session import SessionLocal
from app.integrations.llm.base import LLMError
from app.integrations.llm.factory import get_chat_model
from app.models.agent import AgentConversation
from app.models.profile import Candidate
from app.modules.agent.loop import memories, run_turn, start_conversation
from app.modules.agent.tools import CareerTools


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("login", help="GitHub login of an analysed profile")
    parser.add_argument("--conversation", type=uuid.UUID, help="continue this conversation")
    args = parser.parse_args()
    configure_logging("WARNING")  # keep the chat readable

    try:
        model = get_chat_model()
    except LLMError as exc:
        raise SystemExit(f"Can't start the agent: {exc}") from None
    embedder = get_embedder()
    with SessionLocal() as db:
        candidate = db.scalar(select(Candidate).where(Candidate.github_login == args.login.lower()))
        if candidate is None:
            raise SystemExit(f"No profile for {args.login}. Run app.analyze_cli first.")
        if args.conversation:
            conversation = db.get(AgentConversation, args.conversation)
            if conversation is None or conversation.candidate_id != candidate.id:
                raise SystemExit("No such conversation for this profile.")
        else:
            conversation = start_conversation(db, candidate, model.model)
        print(f"Conversation {conversation.id} ({model.model})")
        for fact in memories(db, candidate.id):
            print(f"  remembered: {fact}")
        print("Ask about jobs, your skills or what to learn. 'quit' to stop.\n")

        while True:
            try:
                text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if text.lower() in {"quit", "exit", "q"}:
                break
            if not text:
                continue
            tools = CareerTools(db, embedder, candidate, conversation.id)
            try:
                result = run_turn(db, conversation, text, model, tools)
            except LLMError as exc:
                db.rollback()
                print(f"\n[model unavailable: {exc}]\n")
                continue
            for call in result.tool_calls:
                status = "error" if call["is_error"] else f"{call['ms']} ms"
                print(f"  - {call['name']}({call['input']}) {status}")
            print(f"\nagent> {result.reply}\n")
            if result.unverified_citations:
                print(f"  ! {result.unverified_citations} citation(s) not backed by a tool result")
            print(
                f"  [{result.stop}; {result.steps} model calls; tokens in {result.input_tokens} "
                f"(cached {result.cache_read_tokens}), out {result.output_tokens}]\n"
            )
    print(f"Continue later with: --conversation {conversation.id}")


if __name__ == "__main__":
    with friendly_db_errors():
        main()
