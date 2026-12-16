"""Hybrid job search: keyword (Postgres full-text) + semantic (pgvector), fused with RRF.

Why both?
  - Keyword search is exact: "Kubernetes", "Go", "SDE-1" must match literally. It misses
    synonyms ("ML" vs "machine learning") and intent ("first job building APIs").
  - Semantic search understands meaning and intent, but can drift: it may rank a
    "Python developer advocate" above a "Python backend engineer".
  Each covers the other's weak spot.

Why Reciprocal Rank Fusion (RRF)?
  The two scores are on different scales (ts_rank vs cosine similarity), so adding them
  directly is meaningless. RRF uses only each job's *rank* in each list:
      score(job) = sum over lists of 1 / (k + rank)
  It needs no tuning or training data, and a job ranked well by both retrievers rises to the
  top. k = 60 comes from the original paper (Cormack et al., 2009) and is a common default.

Hard filters (work mode, experience, country...) are applied inside BOTH retrievers, so
filtering never removes results after ranking.
"""

import uuid
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import Text, func, select, text
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder
from app.models.job import Job, JobEmbedding
from app.repositories.job_repository import apply_filters
from app.schemas.job import JobFilters

SearchMode = Literal["hybrid", "keyword", "semantic"]


@dataclass
class Candidate:
    job_id: uuid.UUID
    keyword_rank: int | None = None  # 1-based position in the keyword list
    keyword_score: float | None = None  # ts_rank_cd
    semantic_rank: int | None = None
    semantic_similarity: float | None = None  # cosine similarity, 1 = same direction
    rrf_score: float = 0.0
    sources: list[str] = field(default_factory=list)


def keyword_search(
    db: Session, query: str, filters: JobFilters, k: int
) -> list[tuple[uuid.UUID, float]]:
    # Match ANY query word, not all of them: "python backend internship" should still find a
    # "Backend Engineer, Python" posting. Postgres's default is AND, which returned nothing
    # for most multi-word queries on real data. ts_rank_cd still ranks jobs matching more
    # words (and matching them in the title) higher, so precision comes from the ranking.
    and_query = func.plainto_tsquery("english", query).cast(Text)
    tsquery = func.to_tsquery("english", func.replace(and_query, " & ", " | "))
    rank = func.ts_rank_cd(Job.search_vector, tsquery, 32)  # 32: normalize to 0..1 range
    stmt = apply_filters(select(Job.id, rank.label("rank")), filters)
    stmt = stmt.where(Job.search_vector.op("@@")(tsquery)).order_by(rank.desc(), Job.id).limit(k)
    return [(row.id, float(row.rank)) for row in db.execute(stmt)]


def semantic_search(
    db: Session, query_vector: list[float], model_name: str, filters: JobFilters, k: int
) -> list[tuple[uuid.UUID, float]]:
    # With filters, an HNSW scan can stop before finding k matching rows. Iterative scans
    # (pgvector >= 0.8) keep scanning until enough rows pass the filters. SET LOCAL lasts
    # only for this transaction.
    db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))
    distance = JobEmbedding.embedding.cosine_distance(query_vector)
    stmt = apply_filters(
        select(Job.id, distance.label("distance")).join(
            JobEmbedding, JobEmbedding.job_id == Job.id
        ),
        filters,
    )
    # Never compare vectors from different models.
    stmt = stmt.where(JobEmbedding.model_name == model_name).order_by(distance).limit(k)
    rows = [(row.id, 1.0 - float(row.distance)) for row in db.execute(stmt)]
    # relaxed_order can return rows slightly out of order; restore exact order.
    return sorted(rows, key=lambda r: -r[1])


def reciprocal_rank_fusion(
    keyword: list[tuple[uuid.UUID, float]],
    semantic: list[tuple[uuid.UUID, float]],
    k: int = 60,
) -> list[Candidate]:
    candidates: dict[uuid.UUID, Candidate] = {}
    for rank, (job_id, score) in enumerate(keyword, start=1):
        c = candidates.setdefault(job_id, Candidate(job_id))
        c.keyword_rank, c.keyword_score = rank, score
        c.rrf_score += 1.0 / (k + rank)
        c.sources.append("keyword")
    for rank, (job_id, similarity) in enumerate(semantic, start=1):
        c = candidates.setdefault(job_id, Candidate(job_id))
        c.semantic_rank, c.semantic_similarity = rank, similarity
        c.rrf_score += 1.0 / (k + rank)
        c.sources.append("semantic")
    # Ties broken by semantic similarity, then id, so results are reproducible.
    return sorted(
        candidates.values(),
        key=lambda c: (-c.rrf_score, -(c.semantic_similarity or 0.0), str(c.job_id)),
    )


def search_jobs(
    db: Session,
    embedder: Embedder,
    query: str,
    filters: JobFilters,
    limit: int,
    mode: SearchMode = "hybrid",
    candidates_per_retriever: int = 50,
    rrf_k: int = 60,
) -> list[Candidate]:
    keyword: list[tuple[uuid.UUID, float]] = []
    semantic: list[tuple[uuid.UUID, float]] = []
    if mode in ("hybrid", "keyword"):
        keyword = keyword_search(db, query, filters, candidates_per_retriever)
    if mode in ("hybrid", "semantic"):
        semantic = semantic_search(
            db, embedder.embed_query(query), embedder.model_name, filters, candidates_per_retriever
        )
    return reciprocal_rank_fusion(keyword, semantic, k=rrf_k)[:limit]
