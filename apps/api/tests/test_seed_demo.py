"""The demo seed used by end-to-end tests: deterministic, offline, idempotent."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder
from app.models.job import Job, JobEmbedding, JobSkill
from app.seed_demo import DEMO_JOBS, seed


def test_seed_is_idempotent_and_complete(db: Session) -> None:
    embedder = HashingEmbedder()
    seed(db, embedder)
    seed(db, embedder)
    assert db.scalar(select(func.count()).select_from(Job)) == len(DEMO_JOBS)
    assert db.scalar(select(func.count()).select_from(JobEmbedding)) == len(DEMO_JOBS)
    assert db.scalar(select(func.count()).select_from(JobSkill)) > len(DEMO_JOBS)
    intern = db.scalars(select(Job).where(Job.title == "Backend Engineer Intern")).one()
    assert "careers@" in intern.description  # gives the contacts step a published address
