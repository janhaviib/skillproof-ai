"""Embed every active job that is new or changed since it was last embedded.

Usage:
    uv run python -m app.embed_cli            # embed pending jobs
    uv run python -m app.embed_cli --reembed  # after changing EMBEDDING_MODEL: redo stale ones
"""

import argparse
import logging
from dataclasses import asdict

from app.ai.embeddings.embedder import get_embedder
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.errors import friendly_db_errors
from app.db.session import SessionLocal
from app.modules.job_intelligence.embed import embed_pending, mark_for_reembedding

logger = logging.getLogger("embed")


def run_embedding(reembed: bool = False) -> None:
    embedder = get_embedder()
    with SessionLocal() as db:
        if reembed:
            flagged = mark_for_reembedding(db, embedder.model_name)
            logger.info("flagged for re-embedding", extra={"jobs": flagged})
        stats = embed_pending(db, embedder, batch_size=get_settings().embedding_batch_size)
    logger.info("embedding finished", extra={"model": embedder.model_name, "stats": asdict(stats)})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reembed", action="store_true", help="re-embed jobs from other models")
    args = parser.parse_args()
    configure_logging()
    run_embedding(reembed=args.reembed)


if __name__ == "__main__":
    with friendly_db_errors():
        main()
