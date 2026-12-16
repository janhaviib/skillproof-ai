"""Ingestion against a real Postgres: inserts, skips unchanged, updates changed, expires removed."""

import logging
from dataclasses import replace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.job_sources.base import SourceError, SourceJob
from app.models.job import IngestionRun, Job
from app.modules.job_intelligence.ingest import BoardConfig, refresh_board

BOARD = BoardConfig(source="lever", slug="acme", name="Acme")


def make_job(external_id: str, title: str = "Backend Engineer", body: str = "Python") -> SourceJob:
    return SourceJob(
        source="lever",
        external_id=external_id,
        company_slug="acme",
        company_name="Acme",
        title=title,
        description_html_or_text=body,
        source_url=f"https://jobs.example/{external_id}",
        location="Bengaluru",
    )


class FakeSource:
    name = "lever"

    def __init__(self, jobs: list[SourceJob] | None = None, fail: bool = False) -> None:
        self.jobs = jobs or []
        self.fail = fail

    def fetch_jobs(self, company_slug: str, company_name: str) -> list[SourceJob]:
        if self.fail:
            raise SourceError("board is down")
        return self.jobs


def jobs_by_id(db: Session) -> dict[str, Job]:
    db.expire_all()
    return {j.external_id: j for j in db.scalars(select(Job))}


def test_first_refresh_inserts_jobs(db: Session) -> None:
    stats = refresh_board(db, FakeSource([make_job("1"), make_job("2")]), BOARD)
    assert (stats.fetched, stats.created, stats.updated) == (2, 2, 0)
    jobs = jobs_by_id(db)
    assert set(jobs) == {"1", "2"}
    assert all(j.status == "active" and j.needs_embedding for j in jobs.values())
    assert jobs["1"].country == "India"


def test_refresh_is_idempotent(db: Session) -> None:
    source = FakeSource([make_job("1"), make_job("2")])
    refresh_board(db, source, BOARD)
    for job in jobs_by_id(db).values():
        job.needs_embedding = False  # pretend Day 2's embedder already processed them
    db.commit()

    stats = refresh_board(db, source, BOARD)
    assert (stats.created, stats.updated, stats.unchanged, stats.expired) == (0, 0, 2, 0)
    assert not any(j.needs_embedding for j in jobs_by_id(db).values())


def test_changed_job_is_updated_and_flagged_for_reembedding(db: Session) -> None:
    refresh_board(db, FakeSource([make_job("1")]), BOARD)
    job = jobs_by_id(db)["1"]
    job.needs_embedding = False
    db.commit()

    changed = replace(make_job("1"), description_html_or_text="Python and Go")
    stats = refresh_board(db, FakeSource([changed]), BOARD)
    assert stats.updated == 1
    job = jobs_by_id(db)["1"]
    assert job.description == "Python and Go"
    assert job.needs_embedding


def test_job_removed_from_board_is_expired_and_revived_if_it_returns(db: Session) -> None:
    refresh_board(db, FakeSource([make_job("1"), make_job("2")]), BOARD)
    stats = refresh_board(db, FakeSource([make_job("1")]), BOARD)
    assert stats.expired == 1
    assert jobs_by_id(db)["2"].status == "expired"

    refresh_board(db, FakeSource([make_job("1"), make_job("2")]), BOARD)
    assert jobs_by_id(db)["2"].status == "active"


def test_failed_board_records_run_and_does_not_expire_jobs(db: Session) -> None:
    refresh_board(db, FakeSource([make_job("1")]), BOARD)
    stats = refresh_board(db, FakeSource(fail=True), BOARD)
    assert stats.expired == 0
    assert jobs_by_id(db)["1"].status == "active"
    runs = db.scalars(select(IngestionRun).order_by(IngestionRun.started_at)).all()
    assert [r.status for r in runs] == ["succeeded", "failed"]
    assert runs[-1].error_message == "SourceError: board is down"


def test_duplicate_posting_in_one_fetch_is_stored_once(db: Session) -> None:
    stats = refresh_board(db, FakeSource([make_job("1"), make_job("1")]), BOARD)
    assert stats.created == 1
    assert len(jobs_by_id(db)) == 1


def test_refresh_logs_at_info_level(db: Session, caplog: pytest.LogCaptureFixture) -> None:
    # Regression: stats keys like "created" collide with LogRecord attributes if passed flat.
    with caplog.at_level(logging.INFO):
        refresh_board(db, FakeSource([make_job("1")]), BOARD)
    record = next(r for r in caplog.records if r.getMessage() == "board refreshed")
    assert record.stats["created"] == 1  # type: ignore[attr-defined]


def test_rule_changes_reach_unchanged_jobs_without_reembedding(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    refresh_board(db, FakeSource([make_job("1")]), BOARD)
    job = jobs_by_id(db)["1"]
    job.needs_embedding = False
    db.commit()

    monkeypatch.setattr(
        "app.modules.job_intelligence.normalize.detect_country", lambda _: "Testland"
    )
    stats = refresh_board(db, FakeSource([make_job("1")]), BOARD)
    job = jobs_by_id(db)["1"]
    assert stats.unchanged == 1
    assert job.country == "Testland"
    assert not job.needs_embedding


class BrokenParserSource(FakeSource):
    def fetch_jobs(self, company_slug: str, company_name: str) -> list[SourceJob]:
        raise KeyError("id")  # e.g. the API changed shape and a field disappeared


def test_unexpected_error_in_one_board_is_isolated(db: Session) -> None:
    refresh_board(db, FakeSource([make_job("1")]), BOARD)
    stats = refresh_board(db, BrokenParserSource(), BOARD)
    assert stats.expired == 0
    assert jobs_by_id(db)["1"].status == "active"
    run = db.scalars(select(IngestionRun).order_by(IngestionRun.started_at.desc())).first()
    assert run is not None and run.status == "failed"
