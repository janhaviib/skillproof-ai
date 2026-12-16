"""Extract the skills each job asks for.

Usage:
    uv run python -m app.job_skills_cli                 # rules, new/changed jobs only
    uv run python -m app.job_skills_cli --llm --limit 20 # also ask the LLM, on a sample
"""

import argparse
import json
import logging
from dataclasses import asdict

from sqlalchemy import func, select

from app.core.logging import configure_logging
from app.db.errors import friendly_db_errors
from app.db.session import SessionLocal
from app.integrations.llm.base import LLMError
from app.integrations.llm.factory import get_llm
from app.models.job import Job
from app.modules.job_intelligence.skills import extract_pending, extract_sample_with_llm

logger = logging.getLogger("job_skills")


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--llm", action="store_true", help="add skills the rules miss (costs tokens)"
    )
    parser.add_argument("--limit", type=int, default=20, help="jobs to send to the LLM")
    parser.add_argument("--country", default=None, help="sample LLM jobs from this country")
    args = parser.parse_args()

    with SessionLocal() as db:
        stats = extract_pending(db)
        logger.info("rules extraction finished", extra={"stats": asdict(stats)})
        if args.llm:
            stmt = select(Job.id).where(Job.status == "active")
            if args.country:
                stmt = stmt.where(func.lower(Job.country) == args.country.lower())
            ids = list(db.scalars(stmt.order_by(func.random()).limit(args.limit)))
            try:
                llm = get_llm()
            except LLMError as exc:
                raise SystemExit(f"LLM unavailable: {exc}") from None
            totals = extract_sample_with_llm(db, llm, ids)
            print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    with friendly_db_errors():
        main()
