"""How well one resume fits one job, and the specific edits that would make it fit better.

Coverage is the weighted share of the job's skills the resume covers, with the same credit
the ranker uses (described 0.5, listed 0.3...), divided by what code-proven skills would earn.
So 100 means "every skill the job asks for, shown in your work"; a list of keywords alone
can't get there. Suggestions are built only from the job's own words and the resume's lines.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job, JobSkill
from app.modules.matching.ranker import CREDIT, IMPORTANCE_WEIGHT
from app.modules.resume.profile import ResumeProfile, candidate_from_resume


@dataclass
class Suggestion:
    kind: str  # missing | show | name_it
    skill: str
    importance: str
    job_says: str
    advice: str
    your_line: str | None = None


@dataclass
class FitSkill:
    skill: str
    importance: str
    your_status: str
    your_line: str | None


@dataclass
class JobFit:
    job: Job
    coverage: float  # 0-100
    required_covered: int
    required_total: int
    matched: list[FitSkill]
    suggestions: list[Suggestion]


def job_fit(db: Session, profile: ResumeProfile, job_id: uuid.UUID) -> JobFit | None:
    job = db.get(Job, job_id)
    if job is None:
        return None
    job_skills = list(db.scalars(select(JobSkill).where(JobSkill.job_id == job_id)))
    held = candidate_from_resume(profile).held
    total = sum(IMPORTANCE_WEIGHT[js.importance] for js in job_skills)
    got = 0.0
    matched: list[FitSkill] = []
    suggestions: list[Suggestion] = []
    for js in sorted(job_skills, key=lambda j: (j.importance != "required", j.skill_name)):
        h = held.get(js.skill_name)
        if h is None:
            suggestions.append(Suggestion(
                "missing", js.skill_name, js.importance, js.snippet,
                f"The job asks for {js.skill_name} and your resume doesn't mention it. "
                "If you have used it, add it to a project or experience bullet; if not, "
                "it's a gap worth a small project.",
            ))  # fmt: skip
            continue
        got += IMPORTANCE_WEIGHT[js.importance] * CREDIT[h.status]
        matched.append(FitSkill(js.skill_name, js.importance, h.status, h.quote))
        if h.status == "listed":
            suggestions.append(Suggestion(
                "show", js.skill_name, js.importance, js.snippet,
                f"{js.skill_name} is only in your skills list. Add a bullet where you used "
                "it, with what you built and a number (users, speed, size).",
                h.quote,
            ))  # fmt: skip
        elif h.status == "implied":
            suggestions.append(Suggestion(
                "name_it", js.skill_name, js.importance, js.snippet,
                f"You show {h.via}, which involves {js.skill_name}, but never name it. "
                f"Say {js.skill_name} explicitly where you describe that work.",
                h.quote,
            ))  # fmt: skip
    order = {"missing": 0, "show": 1, "name_it": 2}
    suggestions.sort(key=lambda s: (s.importance != "required", order[s.kind], s.skill))
    required = [js for js in job_skills if js.importance == "required"]
    return JobFit(
        job=job,
        coverage=round(100 * got / total, 1) if total else 0.0,
        required_covered=sum(1 for js in required if js.skill_name in held),
        required_total=len(required),
        matched=matched,
        suggestions=suggestions,
    )
