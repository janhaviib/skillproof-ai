"""The career agent's tools: thin wrappers over the same functions the HTTP API uses.

Design rules:
- Every tool is scoped to one candidate, fixed when the conversation starts. The model never
  passes a GitHub login, so it cannot read another person's profile, whatever a prompt says.
- Results are compact JSON with stable IDs (`job_id`, `evidence_id`). The agent must cite
  them, and the loop checks every citation against the IDs that tools actually returned.
- Schemas are strict (`additionalProperties: false`, every property required, optional
  values nullable), so tool inputs always parse. Numbers are clamped here, not in the schema.
- Bad input becomes an error result the model can read and correct, never an exception.
"""

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder
from app.ai.retrieval.hybrid import search_jobs
from app.core.config import get_settings
from app.models.agent import AgentMemory
from app.models.job import JobSkill
from app.models.profile import Candidate
from app.modules.matching.gaps import skill_gaps
from app.modules.matching.ranker import (
    CandidateSkills,
    explain,
    load_candidate,
    rank_jobs,
    score_job,
)
from app.repositories import job_repository
from app.repositories.profile_repository import get_profile
from app.schemas.job import JobFilters

logger = logging.getLogger(__name__)

LEVELS = ["intern", "entry", "mid", "senior"]
WORK_MODES = ["remote", "hybrid", "onsite", None]
MAX_MEMORIES = 50
MAX_FACT_CHARS = 300
JOB_DESCRIPTION_CHARS = 3000

_NULLABLE_STRING = {"type": ["string", "null"]}
_LEVEL = {
    "type": "string",
    "enum": LEVELS,
    "description": "Target seniority. Use what the candidate said; if unknown, 'intern'.",
}


def _tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _tool(
        "get_profile",
        "The candidate's skills as evidenced by their analysed GitHub repositories. Each skill "
        "has a status ('demonstrated' = seen in source or tests, 'detected' = only declared in "
        "config/manifests), a confidence and evidence items with an evidence_id and a permalink "
        "to the exact lines. Call this before saying anything about the candidate's skills.",
        {},
    ),
    _tool(
        "search_jobs",
        "Search the live job index (thousands of postings from company career pages) by free "
        "text, combining keyword and semantic search. Use for exploring: 'remote Go jobs', "
        "'ML internships at fintechs'. It does not consider the candidate's skills; use "
        "match_jobs to rank jobs for the candidate.",
        {
            "query": {"type": "string", "description": "What to look for, in plain words."},
            "country": {**_NULLABLE_STRING, "description": "Country name, e.g. 'India', or null."},
            "work_mode": {
                "type": ["string", "null"],
                "enum": WORK_MODES,
                "description": "remote, hybrid, onsite, or null for any.",
            },
            "limit": {"type": "integer", "description": "How many results, 1-15. Usually 8."},
        },
    ),
    _tool(
        "match_jobs",
        "Rank jobs for this candidate: score 0-100 from skill coverage (55%), meaning "
        "similarity (20%), level fit (15%) and freshness (10%), with reasons, matched skills "
        "and missing required skills per job. Use for 'which jobs fit me' questions.",
        {
            "level": _LEVEL,
            "query": {
                **_NULLABLE_STRING,
                "description": "Optional focus, e.g. 'backend payments'; null for all jobs.",
            },
            "country": {**_NULLABLE_STRING, "description": "Country name or null."},
            "limit": {"type": "integer", "description": "How many jobs, 1-15. Usually 5."},
        },
    ),
    _tool(
        "get_job",
        "Full details of one job by job_id: description, required and preferred skills with "
        "the exact phrases the posting uses, and which of them the candidate has or lacks.",
        {"job_id": {"type": "string", "description": "A job_id returned by another tool."}},
    ),
    _tool(
        "skill_gaps",
        "Which skills would raise the candidate's match scores most across their best-matching "
        "jobs, with the average score gain and example postings. 'learn' = not shown at all, "
        "'strengthen' = only declared in config or implied, not shown in code yet.",
        {
            "level": _LEVEL,
            "country": {**_NULLABLE_STRING, "description": "Country name or null."},
            "limit": {"type": "integer", "description": "How many skills, 1-10. Usually 5."},
        },
    ),
    _tool(
        "remember",
        "Save one lasting fact about the candidate's goals or preferences so future "
        "conversations can use it, e.g. 'Wants remote backend internships, prefers India'. "
        "Only for things the candidate stated; not for job data or your own conclusions.",
        {"fact": {"type": "string", "description": "One short sentence, under 300 characters."}},
    ),
]


class ToolInputError(ValueError):
    """The model sent an input the tool can't use; the message tells it how to fix it."""


def _clamp(value: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _date(value: datetime | None) -> str | None:
    return value.date().isoformat() if value else None


@dataclass
class CareerTools:
    db: Session
    embedder: Embedder
    candidate: Candidate
    conversation_id: uuid.UUID | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)  # for logging and evals
    _skills: CandidateSkills | None = field(default=None, init=False, repr=False)

    def run(self, name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
        """Run one tool call. Returns (JSON text for the model, is_error)."""
        handler = getattr(self, f"_tool_{name}", None)
        started = datetime.now(UTC)
        if handler is None:
            result, is_error = {"error": f"unknown tool '{name}'"}, True
        else:
            try:
                result, is_error = handler(**tool_input), False
            except ToolInputError as exc:
                result, is_error = {"error": str(exc)}, True
            except TypeError as exc:  # wrong or missing arguments
                result, is_error = {"error": f"invalid arguments: {exc}"}, True
            except Exception:
                logger.exception("agent tool failed", extra={"tool": name})
                self.db.rollback()
                result, is_error = {"error": "the tool failed unexpectedly; try another way"}, True
        elapsed_ms = round((datetime.now(UTC) - started).total_seconds() * 1000)
        self.calls.append(
            {"name": name, "input": tool_input, "is_error": is_error, "ms": elapsed_ms}
        )
        return json.dumps(result, ensure_ascii=False, default=str), is_error

    def _held(self) -> CandidateSkills:
        if self._skills is None:
            self._skills = load_candidate(self.db, self.candidate.github_login)
            if self._skills is None:
                raise ToolInputError("this candidate has no analysed profile yet")
        return self._skills

    # ---------- tools ----------

    def _tool_get_profile(self) -> dict[str, Any]:
        profile = get_profile(self.db, self.candidate.github_login)
        if profile is None:
            raise ToolInputError("no analysed profile; analyse the GitHub account first")
        skills = [
            {
                "name": s.name,
                "status": s.status,
                "confidence": s.confidence,
                "repositories": s.repositories,
                "evidence": [
                    {
                        "evidence_id": str(e.id),
                        "where": f"{e.repository}/{e.path}:{e.line_start}-{e.line_end}",
                        "type": e.evidence_type,
                        "permalink": e.permalink,
                    }
                    for e in s.evidence[:2]
                ],
            }
            for s in [*profile.demonstrated, *profile.detected][:40]
        ]
        return {
            "github_login": profile.github_login,
            "repositories": [
                {"name": r.full_name, "language": r.primary_language, "summary": r.summary}
                for r in profile.repositories
            ],
            "skills": skills,
        }

    def _tool_search_jobs(
        self, query: str, country: str | None = None, work_mode: str | None = None, limit: int = 8
    ) -> dict[str, Any]:
        if not query.strip():
            raise ToolInputError("query is empty")
        settings = get_settings()
        filters = JobFilters(
            country=country or None,
            work_mode=[work_mode] if work_mode else None,  # type: ignore[list-item]
        )
        hits = search_jobs(
            self.db, self.embedder, query[:300], filters, _clamp(limit, 1, 15, 8),
            candidates_per_retriever=settings.search_candidates_per_retriever,
            rrf_k=settings.rrf_k,
        )  # fmt: skip
        jobs = job_repository.get_jobs_by_ids(self.db, [h.job_id for h in hits])
        return {
            "results": [
                {
                    "job_id": str(j.id),
                    "title": j.title,
                    "company": j.company_name,
                    "location": j.location,
                    "work_mode": j.work_mode,
                    "level": j.experience_level,
                    "min_years": j.experience_min_years,
                    "posted": _date(j.posted_at),
                    "matched_by": h.sources,
                }
                for h in hits
                if (j := jobs.get(h.job_id)) is not None
            ]  # fmt: skip
        }

    def _tool_match_jobs(
        self,
        level: str = "intern",
        query: str | None = None,
        country: str | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        if level not in LEVELS:
            raise ToolInputError(f"level must be one of {LEVELS}")
        ranked, considered = rank_jobs(
            self.db, self._held(), self.embedder, JobFilters(country=country or None),
            level,  # type: ignore[arg-type]
            query=(query or None),
        )  # fmt: skip
        return {
            "jobs_considered": considered,
            "matches": [
                {
                    "job_id": str(s.job.id),
                    "title": s.job.title,
                    "company": s.job.company_name,
                    "location": s.job.location,
                    "work_mode": s.job.work_mode,
                    "level": s.job.experience_level,
                    "score": s.score,
                    "reasons": explain(s),
                    "matched": [f"{m.skill} ({m.your_status})" for m in s.matched],
                    "missing_required": [m.skill for m in s.missing if m.importance == "required"],
                }
                for s in ranked[: _clamp(limit, 1, 15, 5)]
            ],  # fmt: skip
        }

    def _tool_get_job(self, job_id: str) -> dict[str, Any]:
        try:
            jid = uuid.UUID(job_id.strip())
        except ValueError as exc:
            raise ToolInputError("job_id must be a job_id returned by another tool") from exc
        job = job_repository.get_job(self.db, jid)
        if job is None:
            raise ToolInputError(f"no job with job_id {job_id}")
        skills = list(self.db.scalars(select(JobSkill).where(JobSkill.job_id == jid)))
        fit = score_job(job, skills, self._held().held, None, "intern", datetime.now(UTC))
        description = job.description
        if len(description) > JOB_DESCRIPTION_CHARS:
            description = description[:JOB_DESCRIPTION_CHARS] + " [...]"
        return {
            "job_id": str(job.id), "title": job.title, "company": job.company_name,
            "location": job.location, "country": job.country, "work_mode": job.work_mode,
            "level": job.experience_level, "min_years": job.experience_min_years,
            "posted": _date(job.posted_at), "status": job.status,
            "apply_url": job.apply_url or job.source_url,
            "candidate_has": [
                {"skill": m.skill, "importance": m.importance, "status": m.your_status,
                 "job_says": m.job_snippet}
                for m in fit.matched
            ],
            "candidate_lacks": [
                {"skill": m.skill, "importance": m.importance, "job_says": m.job_snippet}
                for m in fit.missing
            ],
            "description": description,
        }  # fmt: skip

    def _tool_skill_gaps(
        self, level: str = "intern", country: str | None = None, limit: int = 5
    ) -> dict[str, Any]:
        if level not in LEVELS:
            raise ToolInputError(f"level must be one of {LEVELS}")
        candidate = self._held()
        ranked, _ = rank_jobs(
            self.db, candidate, self.embedder, JobFilters(country=country or None),
            level,  # type: ignore[arg-type]
        )  # fmt: skip
        top = ranked[:30]
        return {
            "jobs_considered": len(top),
            "gaps": [
                {
                    "skill": g.skill,
                    "kind": g.kind,
                    "current_status": g.current_status,
                    "avg_score_gain": g.avg_score_gain,
                    "required_in": g.required_in,
                    "preferred_in": g.preferred_in,
                    "examples": [f'{t} at {c}: "{q}"' for t, c, q in g.example_jobs[:2]],
                }
                for g in skill_gaps(top, candidate.held, _clamp(limit, 1, 10, 5))
            ],  # fmt: skip
        }

    def _tool_remember(self, fact: str) -> dict[str, Any]:
        fact = " ".join(fact.split())
        if not fact:
            raise ToolInputError("fact is empty")
        if len(fact) > MAX_FACT_CHARS:
            raise ToolInputError(f"fact is longer than {MAX_FACT_CHARS} characters; shorten it")
        existing = list(
            self.db.scalars(
                select(AgentMemory.fact).where(AgentMemory.candidate_id == self.candidate.id)
            )
        )
        if fact.lower() in (f.lower() for f in existing):
            return {"saved": False, "reason": "already remembered"}
        count = self.db.scalar(
            select(func.count())
            .select_from(AgentMemory)
            .where(AgentMemory.candidate_id == self.candidate.id)
        )
        if (count or 0) >= MAX_MEMORIES:
            raise ToolInputError("memory is full; tell the candidate instead of saving")
        self.db.add(
            AgentMemory(
                candidate_id=self.candidate.id, fact=fact, conversation_id=self.conversation_id
            )
        )
        self.db.commit()
        return {"saved": True}
