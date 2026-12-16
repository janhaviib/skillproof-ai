"""Search relevance: keyword vs. semantic vs. hybrid on labelled queries.

Labels are graded per job: 2 = what the query asks for, 1 = partly relevant, 0 = not
relevant. They were made by pooling (the top 10 of every mode for every query, judged once,
as in TREC) and are keyed by `source:external_id`, which is the same on every machine that
ingests the same boards. Jobs come and go, so each run reports how much of the top 10 was
judged; an unjudged job counts as not relevant, which can only understate a system.
"""

import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder
from app.ai.retrieval.hybrid import keyword_search, search_jobs, semantic_search
from app.evals.metrics import ndcg_at_k, precision_at_k, reciprocal_rank
from app.models.job import Job, JobSkill
from app.schemas.job import JobFilters

DATA = Path(__file__).resolve().parents[3] / "data" / "evals"
MODES = ("keyword", "semantic", "hybrid")
K = 10


def job_key(job: Job) -> str:
    return f"{job.source}:{job.external_id}"


def load_queries() -> list[dict[str, str]]:
    queries: list[dict[str, str]] = json.loads((DATA / "search_queries.json").read_text())
    return queries


def load_labels() -> dict[str, dict[str, int]]:
    path = DATA / "search_labels.json"
    labels: dict[str, dict[str, int]] = json.loads(path.read_text()) if path.exists() else {}
    return labels


def ranked_keys(db: Session, embedder: Embedder, query: str, mode: str) -> tuple[list[str], float]:
    start = time.perf_counter()
    hits = search_jobs(db, embedder, query, JobFilters(), K, mode=mode)  # type: ignore[arg-type]
    ms = (time.perf_counter() - start) * 1000
    jobs = {j.id: j for j in db.scalars(select(Job).where(Job.id.in_([h.job_id for h in hits])))}
    return [job_key(jobs[h.job_id]) for h in hits], ms


@dataclass
class ModeResult:
    precision: list[float] = field(default_factory=list)
    ndcg: list[float] = field(default_factory=list)
    mrr: list[float] = field(default_factory=list)
    judged: list[float] = field(default_factory=list)
    latency_ms: list[float] = field(default_factory=list)

    def summary(self) -> dict[str, float]:
        return {
            "P@10": statistics.mean(self.precision),
            "NDCG@10": statistics.mean(self.ndcg),
            "MRR@10": statistics.mean(self.mrr),
            "judged@10": statistics.mean(self.judged),
            # queries where this mode mostly fails: what a user notices most
            "failed (NDCG<0.3)": sum(1 for n in self.ndcg if n < 0.3),
            "p50_ms": statistics.median(self.latency_ms),
        }


def evaluate(db: Session, embedder: Embedder) -> dict[str, Any]:
    labels = load_labels()
    results = {mode: ModeResult() for mode in MODES}
    per_query: list[dict[str, Any]] = []
    for q in load_queries():
        judged = labels.get(q["id"], {})
        row: dict[str, Any] = {"id": q["id"], "query": q["query"]}
        for mode in MODES:
            keys, ms = ranked_keys(db, embedder, q["query"], mode)
            grades = [judged.get(k, 0) for k in keys]
            r = results[mode]
            r.precision.append(precision_at_k(grades, K))
            r.ndcg.append(ndcg_at_k(grades, list(judged.values()), K))
            r.mrr.append(reciprocal_rank(grades, K))
            r.judged.append(sum(1 for k in keys if k in judged) / max(len(keys), 1))
            r.latency_ms.append(ms)
            row[mode] = round(r.ndcg[-1], 3)
        per_query.append(row)
    return {
        "queries": len(per_query),
        "fusion_ablation": fusion_ablation(db, embedder),
        "modes": {mode: r.summary() for mode, r in results.items()},
        "per_query_ndcg": per_query,
    }


KEYWORD_WEIGHTS = (1.0, 0.5, 0.3, 0.0)


def weighted_fusion(
    keyword: list[str], semantic: list[str], keyword_weight: float, k: int = 60
) -> list[str]:
    """RRF with a weight on the keyword list (1.0 is what the app uses). An offline
    experiment only: the app's search is unchanged."""
    scores: dict[str, float] = {}
    for rank, key in enumerate(keyword, start=1):
        scores[key] = scores.get(key, 0.0) + keyword_weight / (k + rank)
    for rank, key in enumerate(semantic, start=1):
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda key: -scores[key])


def fusion_ablation(db: Session, embedder: Embedder, candidates: int = 50) -> list[dict[str, Any]]:
    """NDCG@10 of hybrid search for several keyword weights."""
    labels = load_labels()
    lists = []
    for q in load_queries():
        kw = keyword_search(db, q["query"], JobFilters(), candidates)
        sem = semantic_search(
            db, embedder.embed_query(q["query"]), embedder.model_name, JobFilters(), candidates
        )
        ids = {i for i, _ in kw} | {i for i, _ in sem}
        keys = {j.id: job_key(j) for j in db.scalars(select(Job).where(Job.id.in_(ids)))}
        lists.append((q["id"], [keys[i] for i, _ in kw], [keys[i] for i, _ in sem]))
    rows = []
    for w in KEYWORD_WEIGHTS:
        ndcg, judged = [], []
        for qid, kw_keys, sem_keys in lists:
            top = weighted_fusion(kw_keys, sem_keys, w)[:K]
            graded = labels.get(qid, {})
            ndcg.append(ndcg_at_k([graded.get(k, 0) for k in top], list(graded.values()), K))
            judged.append(sum(1 for k in top if k in graded) / max(len(top), 1))
        rows.append(
            {
                "keyword_weight": w,
                "NDCG@10": statistics.mean(ndcg),
                "failed (NDCG<0.3)": sum(1 for n in ndcg if n < 0.3),
                "judged@10": statistics.mean(judged),
            }
        )
    return rows


def pool(db: Session, embedder: Embedder) -> list[dict[str, Any]]:
    """Unjudged jobs in any mode's top 10, with what a judge needs to grade them."""
    labels = load_labels()
    out: list[dict[str, Any]] = []
    for q in load_queries():
        seen: set[str] = set(labels.get(q["id"], {}))
        for mode in MODES:
            hits = search_jobs(db, embedder, q["query"], JobFilters(), K, mode=mode)  # type: ignore[arg-type]
            for h in hits:
                job = db.get(Job, h.job_id)
                assert job is not None
                key = job_key(job)
                if key in seen:
                    continue
                seen.add(key)
                skills = db.scalars(
                    select(JobSkill.skill_name).where(
                        JobSkill.job_id == job.id, JobSkill.importance == "required"
                    )
                ).all()
                out.append(
                    {
                        "query_id": q["id"],
                        "key": key,
                        "title": job.title,
                        "company": job.company_name,
                        "level": job.experience_level,
                        "skills": sorted(skills)[:12],
                    }
                )
    return out
