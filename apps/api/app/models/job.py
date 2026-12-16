"""Job and ingestion-run tables."""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_jobs_source_external_id"),
        Index("ix_jobs_status_posted_at", "status", "posted_at"),
        Index("ix_jobs_company_slug", "source", "company_slug"),
        Index("ix_jobs_content_hash", "content_hash"),
        Index("ix_jobs_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Where the job came from
    source: Mapped[str] = mapped_column(String(32))  # "greenhouse" | "lever"
    external_id: Mapped[str] = mapped_column(String(128))
    company_slug: Mapped[str] = mapped_column(String(128))  # board token at the source
    source_url: Mapped[str] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text)

    # Normalized content
    title: Mapped[str] = mapped_column(String(300))
    company_name: Mapped[str] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(300))
    country: Mapped[str | None] = mapped_column(String(64))
    work_mode: Mapped[str] = mapped_column(String(16), default="unknown")
    employment_type: Mapped[str] = mapped_column(String(16), default="unknown")
    experience_level: Mapped[str] = mapped_column(String(16), default="unknown")
    experience_min_years: Mapped[int | None] = mapped_column(Integer)
    experience_max_years: Mapped[int | None] = mapped_column(Integer)
    department: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)  # plain text, HTML stripped
    raw: Mapped[dict] = mapped_column(JSONB, default=dict)  # original payload, for debugging

    # Full-text search document, maintained by Postgres itself (a generated column).
    # Weights: title matters most (A), then company and department (B), then the body (C).
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(company_name, '') || ' ' || "
            "coalesce(department, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(description, '')), 'C')",
            persisted=True,
        ),
    )

    # Freshness and change tracking
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | expired
    needs_embedding: Mapped[bool] = mapped_column(Boolean, default=True)
    # "<extractor version>:<content_hash>" of the last skill extraction; differs -> re-extract
    skills_version: Mapped[str | None] = mapped_column(String(100))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class IngestionRun(Base):
    """One fetch of one company's job board. Gives an audit trail of every refresh."""

    __tablename__ = "ingestion_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(32))
    company_slug: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))  # succeeded | failed
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    expired: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


EMBEDDING_DIMENSIONS = 384  # must match the configured model; changing it needs a migration


class JobEmbedding(Base):
    """One vector per job. Kept in its own table so jobs stay light to query, and so the
    model that produced each vector is recorded: vectors from different models must never
    be compared with each other."""

    __tablename__ = "job_embeddings"
    __table_args__ = (
        Index(
            "ix_job_embeddings_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    model_name: Mapped[str] = mapped_column(String(128))
    content_hash: Mapped[str] = mapped_column(String(64))  # job content this vector represents
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JobSkill(Base):
    """A skill a job asks for, with the sentence that asks for it."""

    __tablename__ = "job_skills"
    __table_args__ = (
        UniqueConstraint("job_id", "skill_name", name="uq_job_skills_job_skill"),
        Index("ix_job_skills_skill_name", "skill_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), index=True
    )
    skill_name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(32))
    importance: Mapped[str] = mapped_column(String(16))  # required | preferred
    snippet: Mapped[str] = mapped_column(Text)  # the job's own words, <= 240 chars
    extractor: Mapped[str] = mapped_column(String(8))  # rules | llm
