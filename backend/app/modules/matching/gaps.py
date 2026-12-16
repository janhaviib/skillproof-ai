"""Skill gaps: which skill would raise your match scores the most?

For each skill your top jobs ask for that you don't have (or have only weakly), re-score
every one of those jobs as if you had *demonstrated* it, and average the gain. Ranking by
that gain, rather than by how often a skill appears, favours skills that matter in the
jobs that already suit you, and weights required skills above nice-to-haves automatically.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from app.models.job import JobSkill
from app.modules.matching.ranker import HeldSkill, ScoredJob, skill_score
from app.modules.skill_evidence.catalogue import skill_category

WEIGHT_SKILLS = 0.55  # same weight as in the ranker: only the skills component changes


@dataclass
class Gap:
    skill: str
    category: str
    kind: str  # "learn" (you don't have it) | "strengthen" (detected/implied -> demonstrated)
    current_status: str | None
    avg_score_gain: float  # points on the 0-100 scale, averaged over all jobs considered
    required_in: int
    preferred_in: int
    example_jobs: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # (title, company, snippet)


def skill_gaps(
    top: list[ScoredJob],
    held: dict[str, HeldSkill],
    limit: int = 10,
) -> list[Gap]:
    if not top:
        return []
    gains: dict[str, float] = defaultdict(float)
    required_in: dict[str, int] = defaultdict(int)
    preferred_in: dict[str, int] = defaultdict(int)
    examples: dict[str, list[tuple[str, str, str]]] = defaultdict(list)

    for s in top:
        skills: list[JobSkill] = s.job_skills
        base = skill_score(skills, held)
        for js in skills:
            current = held.get(js.skill_name)
            if current is not None and current.status == "demonstrated":
                continue
            upgraded = dict(held)
            upgraded[js.skill_name] = HeldSkill("demonstrated", None)
            gains[js.skill_name] += 100 * WEIGHT_SKILLS * (skill_score(skills, upgraded) - base)
            if js.importance == "required":
                required_in[js.skill_name] += 1
            else:
                preferred_in[js.skill_name] += 1
            if len(examples[js.skill_name]) < 3:
                examples[js.skill_name].append((s.job.title, s.job.company_name, js.snippet))

    gaps = [
        Gap(
            skill=name,
            category=skill_category(name, "other"),
            kind="learn" if name not in held else "strengthen",
            current_status=held[name].status if name in held else None,
            avg_score_gain=round(total / len(top), 2),
            required_in=required_in[name],
            preferred_in=preferred_in[name],
            example_jobs=examples[name],
        )
        for name, total in gains.items()
    ]
    gaps.sort(key=lambda g: (-g.avg_score_gain, g.skill))
    return gaps[:limit]
