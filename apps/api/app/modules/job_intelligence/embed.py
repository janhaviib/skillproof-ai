"""Embed jobs that are new or changed (needs_embedding = True), in batches.

Ingestion sets needs_embedding only when a job's content hash changes, so a daily refresh
re-embeds a handful of jobs, not all of them. Safe to re-run: a job is marked done only
after its vector is written, in the same transaction.
"""

import logging
import time
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder
from app.models.job import Job, JobEmbedding

logger = logging.getLogger(__name__)

MAX_DESCRIPTION_CHARS = 2000  # the model reads ~512 tokens; more text is wasted work


def job_to_text(job: Job) -> str:
    """What the model 'reads' for a job. Title and key facts first, since the model
    truncates long inputs and the description's tail is often boilerplate."""
    facts = " · ".join(
        x
        for x in (job.company_name, job.location, job.work_mode, job.employment_type)
        if x and x != "unknown"
    )
    return f"{job.title}\n{facts}\n{job.description[:MAX_DESCRIPTION_CHARS]}"


@dataclass
class EmbedStats:
    embedded: int = 0
    seconds: float = 0.0


def embed_pending(db: Session, embedder: Embedder, batch_size: int = 64) -> EmbedStats:
    stats = EmbedStats()
    started = time.perf_counter()
    while True:
        jobs = db.scalars(
            select(Job)
            .where(Job.needs_embedding.is_(True), Job.status == "active")
            .order_by(Job.id)
            .limit(batch_size)
        ).all()
        if not jobs:
            break
        vectors = embedder.embed_passages([job_to_text(j) for j in jobs])
        rows = [
            {
                "job_id": job.id,
                "model_name": embedder.model_name,
                "content_hash": job.content_hash,
                "embedding": vector,
            }
            for job, vector in zip(jobs, vectors, strict=True)
        ]
        stmt = insert(JobEmbedding).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=[JobEmbedding.job_id],
            set_={
                "model_name": stmt.excluded.model_name,
                "content_hash": stmt.excluded.content_hash,
                "embedding": stmt.excluded.embedding,
                "created_at": stmt.excluded.created_at,
            },
        )
        db.execute(stmt)
        for job in jobs:
            job.needs_embedding = False
        db.commit()
        stats.embedded += len(jobs)
        logger.info("embedded batch", extra={"done": stats.embedded})
    stats.seconds = round(time.perf_counter() - started, 1)
    return stats


def mark_for_reembedding(db: Session, model_name: str) -> int:
    """After switching models: flag every active job whose vector came from another model."""
    stale = select(JobEmbedding.job_id).where(JobEmbedding.model_name != model_name)
    missing = select(Job.id).where(~Job.id.in_(select(JobEmbedding.job_id)))
    result = db.execute(
        update(Job)
        .where(Job.status == "active", Job.id.in_(stale.union(missing)))
        .values(needs_embedding=True)
    )
    db.commit()
    return result.rowcount  # type: ignore[attr-defined, no-any-return]
