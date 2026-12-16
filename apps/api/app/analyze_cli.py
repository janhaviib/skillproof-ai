"""Analyse a GitHub user's public repositories into an evidence-backed skill profile.

Usage:
    uv run python -m app.analyze_cli janhaviib                     # latest 6 repos, rules + LLM
    uv run python -m app.analyze_cli janhaviib --no-llm            # deterministic rules only
    uv run python -m app.analyze_cli janhaviib --repo janhaviib/skillproof-ai
"""

import argparse
import json
import logging

import httpx

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.errors import friendly_db_errors
from app.db.session import SessionLocal
from app.integrations.github.client import GitHubClient
from app.integrations.llm.base import LLMError
from app.integrations.llm.factory import get_llm
from app.models.profile import AnalysisRun
from app.modules.developer_intelligence.analyze import get_or_create_candidate, run_analysis
from app.repositories.profile_repository import get_profile

logger = logging.getLogger("analyze")


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("username")
    parser.add_argument("--repo", action="append", help="owner/name; repeat to analyse several")
    parser.add_argument("--max-repos", type=int, default=None)
    parser.add_argument("--no-llm", action="store_true", help="skip the LLM; manifest rules only")
    args = parser.parse_args()

    settings = get_settings()
    llm = None
    if not args.no_llm:
        try:
            llm = get_llm()
        except LLMError as exc:
            print(f"LLM unavailable, analysing with rules only: {exc}\n")
    with (
        httpx.Client(timeout=settings.http_timeout_seconds, follow_redirects=True) as http,
        SessionLocal() as db,
    ):
        candidate = get_or_create_candidate(db, args.username)
        run = AnalysisRun(candidate_id=candidate.id, use_llm=llm is not None, stats={})
        db.add(run)
        db.commit()
        run = run_analysis(
            db, run.id, GitHubClient(http, settings.github_token), llm, args.repo, args.max_repos
        )
        logger.info(
            "analysis finished",
            extra={"stats": {"status": run.status, "tokens_in": run.input_tokens,
                             "tokens_out": run.output_tokens, "error": run.error_message}},
        )  # fmt: skip
        profile = get_profile(db, args.username)
        if profile:
            print(json.dumps(run.stats, indent=2))
            for group in ("demonstrated", "detected"):
                skills = getattr(profile, group)
                print(f"\n{group.upper()} ({len(skills)})")
                for s in skills:
                    top = s.evidence[0]
                    where = f"{top.path}:{top.line_start}-{top.line_end}"
                    print(f"  {s.confidence:.2f}  {s.name:<22} {where}")


if __name__ == "__main__":
    with friendly_db_errors():
        main()
