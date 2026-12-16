"""Keep the jobs index in sync with company job boards.

For each company board, one refresh does:
  1. fetch all current postings,
  2. normalize them,
  3. upsert by (source, external_id):
       - new posting            -> insert, needs_embedding = True
       - content hash changed   -> update, needs_embedding = True   (re-embed only these)
       - content hash unchanged -> refresh derived fields + last_seen_at, no re-embedding
  4. mark active jobs from this board that were NOT in the fetch as expired.

Running it twice in a row is safe (idempotent): the second run changes nothing but timestamps.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlalchemy import select, true, update
from sqlalchemy.orm import Session

from app.integrations.job_sources.base import JobSource, SourceError
from app.models.job import IngestionRun, Job
from app.modules.job_intelligence.normalize import NormalizedJob, normalize

logger = logging.getLogger(__name__)


@dataclass
class BoardConfig:
    source: str
    slug: str
    name: str
    domain: str | None = None  # the company's email/web domain, for outreach
    github_org: str | None = None  # its GitHub organisation, if it has a public one


@dataclass
class RefreshStats:
    fetched: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    expired: int = 0


def load_board_configs(path: Path) -> list[BoardConfig]:
    data = yaml.safe_load(path.read_text()) or {}
    boards = []
    for source in ("greenhouse", "lever"):
        for entry in data.get(source) or []:
            boards.append(
                BoardConfig(
                    source=source,
                    slug=entry["slug"],
                    name=entry["name"],
                    domain=entry.get("domain"),
                    github_org=entry.get("github_org"),
                )
            )
    return boards


def _apply(job: Job, n: NormalizedJob) -> None:
    for field, value in asdict(n).items():
        setattr(job, field, value)


def upsert_jobs(db: Session, jobs: list[NormalizedJob], now: datetime) -> RefreshStats:
    stats = RefreshStats(fetched=len(jobs))
    if not jobs:
        return stats
    source = jobs[0].source
    existing = {
        j.external_id: j
        for j in db.scalars(
            select(Job).where(
                Job.source == source, Job.external_id.in_([n.external_id for n in jobs])
            )
        )
    }
    seen: set[str] = set()
    for n in jobs:
        if n.external_id in seen:  # a board listing the same posting twice
            continue
        seen.add(n.external_id)
        job = existing.get(n.external_id)
        if job is None:
            job = Job(first_seen_at=now, last_seen_at=now, status="active", needs_embedding=True)
            _apply(job, n)
            db.add(job)
            stats.created += 1
        elif job.content_hash != n.content_hash or job.status != "active":
            _apply(job, n)
            job.status = "active"
            job.needs_embedding = True
            job.last_seen_at = now
            stats.updated += 1
        else:
            # Same text, so no re-embedding. Still re-apply the derived fields, so that
            # improvements to the normalization rules reach existing jobs on the next refresh.
            _apply(job, n)
            job.last_seen_at = now
            stats.unchanged += 1
    return stats


def expire_missing(db: Session, source: str, company_slug: str, seen_ids: set[str]) -> int:
    """A posting that disappeared from its board is no longer open: never recommend it."""
    stmt = (
        update(Job)
        .where(
            Job.source == source,
            Job.company_slug == company_slug,
            Job.status == "active",
            Job.external_id.not_in(seen_ids) if seen_ids else true(),
        )
        .values(status="expired")
    )
    return db.execute(stmt).rowcount  # type: ignore[attr-defined, no-any-return]


def refresh_board(db: Session, source: JobSource, board: BoardConfig) -> RefreshStats:
    started = datetime.now(UTC)
    run = IngestionRun(
        source=board.source, company_slug=board.slug, status="running", started_at=started
    )
    try:
        fetched = source.fetch_jobs(board.slug, board.name)
        normalized = [normalize(j) for j in fetched if j.title]
        stats = upsert_jobs(db, normalized, started)
        stats.expired = expire_missing(
            db, board.source, board.slug, {n.external_id for n in normalized}
        )
        run.status = "succeeded"
    except Exception as exc:
        # A broken board must not stop the other boards, and must not expire its jobs.
        # Catch everything (not only SourceError): an API that silently changes shape raises
        # KeyError/TypeError in the parser, and that must be isolated to this board too.
        db.rollback()
        stats = RefreshStats()
        run.status = "failed"
        run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
        log = logger.warning if isinstance(exc, SourceError) else logger.exception
        log("board refresh failed", extra={"board": board.slug, "error": str(exc)})
    for field, value in asdict(stats).items():
        setattr(run, field, value)
    run.finished_at = datetime.now(UTC)
    db.add(run)
    db.commit()
    logger.info(
        "board refreshed", extra={"board": board.slug, "status": run.status, "stats": asdict(stats)}
    )
    return stats
