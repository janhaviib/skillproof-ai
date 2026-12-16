"""Rank jobs for a candidate, with a score anyone can check by hand.

    score = 100 * (0.55 * skills + 0.20 * semantic + 0.15 * level + 0.10 * freshness)

skills     Weighted coverage of the job's skills. Required weight 1, preferred 0.5. Credit
           per skill depends on how strong the candidate's evidence is: demonstrated 1.0,
           detected 0.6, implied by another skill 0.4 (FastAPI implies Python). One extra
           unit of weight is added to the denominator, so a job that lists only one skill
           can't score 100% on that alone.
semantic   Cosine similarity between the profile (skills + project summaries + optional
           query) and the job, rescaled from the range bge-small actually produces.
level      How well the job's seniority fits the level asked for. Incompatible levels are
           filtered out before scoring (an intern never sees "Senior Staff Engineer").
freshness  1 for a job posted today, falling to 0 at 120 days; 0.5 when the date is unknown.

The weights are a starting point, chosen by hand. Day 6 evaluates them against labeled data.
"""

import re
import threading
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder
from app.ai.retrieval.hybrid import semantic_search
from app.core.config import get_settings
from app.models.job import Job, JobEmbedding, JobSkill
from app.modules.skill_evidence.catalogue import canonical_skill, implied_skills
from app.repositories.job_repository import apply_filters
from app.repositories.profile_repository import get_profile
from app.schemas.job import JobFilters

Level = Literal["intern", "entry", "mid", "senior"]
Function = Literal["engineering", "data", "design", "product", "business", "other"]

# Job function from the title. Order matters: "Data Engineer" is data, "Sales Engineer" business.
_BUSINESS = (
    r"\b(?:sales|account (?:executive|manager)|solutions? (?:engineer|architect|consultant)|"
    r"customer success|marketing|partner|business development|recruit|talent|counsel|legal|"
    r"finance|tax|accountant|payroll|hr\b|people)"
)
_DATA = r"\b(?:data|analytics|machine learning|ml\b|ai engineer|scientist|applied ai)"
_DESIGN = r"\b(?:design|designer|ux|ui/ux)\b"
_PRODUCT = r"\b(?:product manager|program manager|product owner|product lead)\b"
_ENGINEERING = (
    r"\b(?:engineer|engineering|developer|sde|swe|software|backend|frontend|full[- ]?stack|"
    r"devops|sre|programmer|technical staff|architect)"
)
_FUNCTIONS: list[tuple[Function, re.Pattern[str]]] = [
    ("business", re.compile(_BUSINESS, re.I)),
    ("data", re.compile(_DATA, re.I)),
    ("design", re.compile(_DESIGN, re.I)),
    ("product", re.compile(_PRODUCT, re.I)),
    ("engineering", re.compile(_ENGINEERING, re.I)),
]


def job_function(title: str) -> Function:
    for name, pattern in _FUNCTIONS:
        if pattern.search(title):
            return name
    return "other"


Status = Literal["demonstrated", "detected", "described", "implied", "listed"]
# Strongest first. Code beats a resume line; a resume bullet that uses a skill beats a bare list.
STATUS_ORDER: tuple[Status, ...] = ("demonstrated", "detected", "described", "implied", "listed")

WEIGHTS = {"skills": 0.55, "semantic": 0.20, "level": 0.15, "freshness": 0.10}
CREDIT: dict[str, float] = {
    "demonstrated": 1.0,  # shown in code, with a permalink
    "detected": 0.6,  # in a manifest or config
    "described": 0.5,  # used in a resume experience or project bullet
    "implied": 0.4,  # follows from another skill (FastAPI implies Python)
    "listed": 0.3,  # only named in a resume skills list
}
IMPORTANCE_WEIGHT = {"required": 1.0, "preferred": 0.5}
SMOOTHING = 1.0
SEMANTIC_FLOOR, SEMANTIC_CEIL = 0.50, 0.70  # measured: p10 0.53, p90 0.65 on live jobs
FRESH_DAYS = 120
SEMANTIC_POOL = 300

# Which job levels a candidate at each level can see, and how well each fits.
LEVEL_FIT: dict[Level, dict[str, float]] = {
    "intern": {"intern": 1.0, "entry": 0.7, "unknown": 0.4},
    "entry": {"entry": 1.0, "intern": 0.6, "mid": 0.3, "unknown": 0.5},
    "mid": {"mid": 1.0, "entry": 0.6, "senior": 0.3, "unknown": 0.5},
    "senior": {"senior": 1.0, "mid": 0.6, "unknown": 0.5},
}
MAX_MIN_YEARS: dict[Level, int] = {"intern": 1, "entry": 2, "mid": 6, "senior": 99}


@dataclass
class HeldSkill:
    status: Status
    evidence_url: str | None
    via: str | None = None  # for implied skills: which skill implied it
    quote: str | None = None  # for resume skills: the line that shows it


@dataclass
class MatchedSkill:
    skill: str
    importance: str
    your_status: Status
    via: str | None
    your_evidence: str | None
    job_snippet: str
    your_quote: str | None = None


@dataclass
class MissingSkill:
    skill: str
    importance: str
    job_snippet: str


@dataclass
class ScoredJob:
    job: Job
    score: float
    components: dict[str, float]
    matched: list[MatchedSkill]
    missing: list[MissingSkill]
    semantic_similarity: float | None
    job_skills: list[JobSkill] = field(default_factory=list)
    similar_postings: list[uuid.UUID] = field(default_factory=list)


@dataclass
class CandidateSkills:
    login: str
    held: dict[str, HeldSkill]
    profile_text: str


def load_candidate(db: Session, login: str) -> CandidateSkills | None:
    profile = get_profile(db, login)
    if profile is None:
        return None
    held: dict[str, HeldSkill] = {}
    for s in [*profile.demonstrated, *profile.detected]:
        name = canonical_skill(s.name)
        current = held.get(name)
        status: Status = "demonstrated" if s.status == "demonstrated" else "detected"
        if current is None or (current.status != "demonstrated" and status == "demonstrated"):
            held[name] = HeldSkill(status, s.evidence[0].permalink if s.evidence else None)
    if profile.repositories and "Git" not in held:
        # Public repositories with commits are themselves evidence of using Git.
        held["Git"] = HeldSkill("detected", profile.repositories[0].html_url)
    for name in list(held):
        for implied in implied_skills(name):
            if implied not in held:
                held[implied] = HeldSkill("implied", held[name].evidence_url, via=name)
    summaries = [r.summary for r in profile.repositories if r.summary]
    ordered = sorted(held, key=lambda n: STATUS_ORDER.index(held[n].status))
    text = "Skills: " + ", ".join(ordered[:40])
    if summaries:
        text += ". Projects: " + " ".join(summaries[:5])
    return CandidateSkills(profile.github_login, held, text)


def _rescale(sim: float | None) -> float:
    if sim is None:
        return 0.0
    return min(1.0, max(0.0, (sim - SEMANTIC_FLOOR) / (SEMANTIC_CEIL - SEMANTIC_FLOOR)))


def _freshness(posted_at: datetime | None, now: datetime) -> float:
    if posted_at is None:
        return 0.5
    age = (now - posted_at).total_seconds() / 86400
    return max(0.0, 1.0 - max(age, 0) / FRESH_DAYS)


def skill_score(job_skills: list[JobSkill], held: dict[str, HeldSkill]) -> float:
    total = sum(IMPORTANCE_WEIGHT[js.importance] for js in job_skills)
    got = sum(
        IMPORTANCE_WEIGHT[js.importance] * CREDIT[held[js.skill_name].status]
        for js in job_skills
        if js.skill_name in held
    )
    return got / (total + SMOOTHING) if total else 0.0


def score_job(
    job: Job,
    job_skills: list[JobSkill],
    held: dict[str, HeldSkill],
    similarity: float | None,
    level: Level,
    now: datetime,
) -> ScoredJob:
    components = {
        "skills": skill_score(job_skills, held),
        "semantic": _rescale(similarity),
        "level": LEVEL_FIT[level].get(job.experience_level, 0.0),
        "freshness": _freshness(job.posted_at, now),
    }
    score = 100 * sum(WEIGHTS[k] * v for k, v in components.items())
    matched, missing = [], []
    for js in sorted(job_skills, key=lambda j: (j.importance != "required", j.skill_name)):
        h = held.get(js.skill_name)
        if h:
            matched.append(
                MatchedSkill(
                    js.skill_name,
                    js.importance,
                    h.status,
                    h.via,
                    h.evidence_url,
                    js.snippet,
                    h.quote,
                )  # fmt: skip
            )
        else:
            missing.append(MissingSkill(js.skill_name, js.importance, js.snippet))
    return ScoredJob(job, round(score, 1), {k: round(v, 3) for k, v in components.items()},
                     matched, missing, similarity, list(job_skills))  # fmt: skip


_TITLE_NOISE = re.compile(r"\(.*?\)|\[.*?\]|\b(?:i{1,3}|iv|[1-4])\b|[,|/–—-].*$")


def title_key(job: Job) -> tuple[str, str]:
    """Postings that differ only by location, team suffix or number are near-duplicates."""
    title = _TITLE_NOISE.sub(" ", job.title.lower())
    return job.company_name.lower(), " ".join(title.split())


def eligible_filters(filters: JobFilters, level: Level) -> JobFilters:
    allowed = list(LEVEL_FIT[level])
    if filters.experience_level:
        allowed = [lv for lv in allowed if lv in filters.experience_level]
    return filters.model_copy(update={"experience_level": allowed})  # type: ignore[arg-type]


_ranking_slots: threading.BoundedSemaphore | None = None


def _slots() -> threading.BoundedSemaphore | None:
    """Bounds rankings in flight (MATCHING_CONCURRENCY). Each holds a pool of jobs with their
    skills in memory; on a small host, parallel rankings are what risks running out of it."""
    global _ranking_slots
    limit = get_settings().matching_concurrency
    if limit and _ranking_slots is None:
        _ranking_slots = threading.BoundedSemaphore(limit)
    return _ranking_slots


def rank_jobs(
    db: Session,
    candidate: CandidateSkills,
    embedder: Embedder,
    filters: JobFilters,
    level: Level,
    query: str | None = None,
    now: datetime | None = None,
    functions: tuple[Function, ...] = ("engineering", "data"),
) -> tuple[list[ScoredJob], int]:
    """All eligible jobs, scored and de-duplicated, best first. Returns (jobs, considered)."""
    slots = _slots()
    if slots is None:
        return _rank_jobs(db, candidate, embedder, filters, level, query, now, functions)
    with slots:
        return _rank_jobs(db, candidate, embedder, filters, level, query, now, functions)


def _rank_jobs(
    db: Session,
    candidate: CandidateSkills,
    embedder: Embedder,
    filters: JobFilters,
    level: Level,
    query: str | None = None,
    now: datetime | None = None,
    functions: tuple[Function, ...] = ("engineering", "data"),
) -> tuple[list[ScoredJob], int]:
    now = now or datetime.now(UTC)
    filters = eligible_filters(filters, level)
    if not filters.experience_level:
        return [], 0
    held_names = list(candidate.held)

    # Pool: jobs that ask for at least one skill the candidate has, plus the jobs most similar
    # in meaning (catches relevant jobs whose skills the catalogue doesn't know).
    skill_pool = set(
        db.scalars(
            apply_filters(select(Job.id).join(JobSkill, JobSkill.job_id == Job.id), filters)
            .where(JobSkill.skill_name.in_(held_names))
            .distinct()
        )
    )
    profile_text = candidate.profile_text + (f". Looking for: {query}" if query else "")
    vector = embedder.embed_query(profile_text)
    semantic = dict(semantic_search(db, vector, embedder.model_name, filters, SEMANTIC_POOL))
    pool = skill_pool | set(semantic)
    if not pool:
        return [], 0

    # Exact similarity for everything in the pool (the HNSW top-300 covers only part of it).
    missing_sim = [jid for jid in pool if jid not in semantic]
    if missing_sim:
        distance = JobEmbedding.embedding.cosine_distance(vector)
        rows = db.execute(
            select(JobEmbedding.job_id, distance)
            .where(JobEmbedding.job_id.in_(missing_sim))
            .where(JobEmbedding.model_name == embedder.model_name)
        )
        semantic.update({jid: 1.0 - float(d) for jid, d in rows})

    jobs = {j.id: j for j in db.scalars(select(Job).where(Job.id.in_(pool)))}
    skills_by_job: dict[uuid.UUID, list[JobSkill]] = defaultdict(list)
    for js in db.scalars(select(JobSkill).where(JobSkill.job_id.in_(pool))):
        skills_by_job[js.job_id].append(js)

    scored: list[ScoredJob] = []
    for jid, job in jobs.items():
        if job.experience_min_years is not None and job.experience_min_years > MAX_MIN_YEARS[level]:
            continue  # "3+ years" is not an internship, whatever the title says
        if job_function(job.title) not in functions:
            continue  # a GitHub profile says nothing about fit for sales or design roles
        result = score_job(
            job, skills_by_job.get(jid, []), candidate.held, semantic.get(jid), level, now
        )
        if not result.matched:
            continue  # no shared skill: we couldn't explain why it's a match
        scored.append(result)
    scored.sort(key=lambda s: (-s.score, s.job.title, str(s.job.id)))

    best: dict[tuple[str, str], ScoredJob] = {}
    deduped: list[ScoredJob] = []
    for s in scored:
        key = title_key(s.job)
        if key in best:
            best[key].similar_postings.append(s.job.id)
            continue
        best[key] = s
        deduped.append(s)
    return deduped, len(scored)


def explain(s: ScoredJob) -> list[str]:
    """Short human-readable reasons, built only from the numbers above."""
    reasons: list[str] = []
    req = [m for m in s.matched if m.importance == "required"]
    req_total = req + [m for m in s.missing if m.importance == "required"]
    if req_total:
        reasons.append(f"You have {len(req)} of {len(req_total)} required skills")
    demo = [m.skill for m in s.matched if m.your_status == "demonstrated"]
    if demo:
        reasons.append("Shown in your code: " + ", ".join(demo[:4]))
    miss = [m.skill for m in s.missing if m.importance == "required"]
    if miss:
        reasons.append("Missing: " + ", ".join(miss[:4]))
    if s.components["level"] >= 1.0:
        reasons.append(f"Level fits ({s.job.experience_level})")
    if s.job.posted_at is not None and s.components["freshness"] >= 0.75:
        reasons.append("Posted recently")
    return reasons
