"""Refresh the jobs index from every board in data/sources/companies.yaml.

Usage:
    uv run python -m app.ingest_cli                 # all boards
    uv run python -m app.ingest_cli --only stripe   # one board (by slug)
    uv run python -m app.ingest_cli --embed         # then embed new/changed jobs
Skills of new/changed jobs are always extracted afterwards (rules, no LLM).
"""

import argparse
import logging
from dataclasses import asdict

import httpx

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.errors import friendly_db_errors
from app.db.session import SessionLocal
from app.integrations.job_sources.base import JobSource
from app.integrations.job_sources.greenhouse import GreenhouseSource
from app.integrations.job_sources.lever import LeverSource
from app.modules.job_intelligence.ingest import RefreshStats, load_board_configs, refresh_board
from app.modules.job_intelligence.skills import extract_pending

logger = logging.getLogger("ingest")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="refresh only the board with this slug")
    parser.add_argument("--embed", action="store_true", help="embed new/changed jobs afterwards")
    args = parser.parse_args()

    configure_logging()
    settings = get_settings()
    boards = load_board_configs(settings.job_sources_file)
    if args.only:
        boards = [b for b in boards if b.slug == args.only]

    totals = RefreshStats()
    headers = {"User-Agent": "SkillProofAI-job-indexer/0.1"}
    with httpx.Client(timeout=settings.http_timeout_seconds, headers=headers) as client:
        sources: dict[str, JobSource] = {
            "greenhouse": GreenhouseSource(client, settings.http_max_retries),
            "lever": LeverSource(client, settings.http_max_retries),
        }
        for board in boards:
            with SessionLocal() as db:
                stats = refresh_board(db, sources[board.source], board)
            for field, value in asdict(stats).items():
                setattr(totals, field, getattr(totals, field) + value)
    logger.info("ingestion finished", extra={"boards": len(boards), "stats": asdict(totals)})

    # Skills of new/changed jobs: rules only, a few seconds for a normal refresh.
    with SessionLocal() as db:
        skill_stats = extract_pending(db)
    logger.info("job skills extracted", extra={"stats": asdict(skill_stats)})

    if args.embed:
        from app.embed_cli import run_embedding

        run_embedding()


if __name__ == "__main__":
    with friendly_db_errors():
        main()
