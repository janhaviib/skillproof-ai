"""Read side of candidate profiles: one row per skill, with its best evidence."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.profile import (
    AnalysisRun,
    Candidate,
    Repository,
    RepositoryEvidence,
    Skill,
    SkillEvidence,
)
from app.schemas.profile import EvidenceOut, ProfileOut, RepositoryOut, SkillOut

MAX_EVIDENCE_PER_SKILL = 5
# A run still "enriching" after this long was cut off (say, the server restarted).
ENRICHING_STALE_AFTER = timedelta(minutes=20)


def ai_still_reading(db: Session, candidate: Candidate) -> bool:
    """True while the latest analysis has stored the rule results and the LLM is reading."""
    latest = db.scalars(
        select(AnalysisRun)
        .where(AnalysisRun.candidate_id == candidate.id)
        .order_by(AnalysisRun.created_at.desc())
        .limit(1)
    ).first()
    return (
        latest is not None
        and latest.status == "enriching"
        and datetime.now(UTC) - latest.created_at < ENRICHING_STALE_AFTER
    )


def skill_confidence(evidence_confidences: list[float], repo_count: int) -> float:
    """Best single piece of evidence, plus a small bonus for each extra repository that
    shows the skill (repeated use across projects is a stronger signal). Capped below 1:
    a code sample is never proof; that's what the assessment step (Day 5+) is for."""
    if not evidence_confidences:
        return 0.0
    return round(min(0.95, max(evidence_confidences) + 0.05 * max(0, repo_count - 1)), 2)


def get_profile(db: Session, login: str) -> ProfileOut | None:
    candidate = db.scalar(select(Candidate).where(Candidate.github_login == login.lower()))
    if candidate is None:
        return None
    rows = db.execute(
        select(SkillEvidence, Skill, RepositoryEvidence, Repository)
        .join(Skill, Skill.id == SkillEvidence.skill_id)
        .join(RepositoryEvidence, RepositoryEvidence.id == SkillEvidence.evidence_id)
        .join(Repository, Repository.id == RepositoryEvidence.repository_id)
        .where(SkillEvidence.candidate_id == candidate.id)
    ).all()

    grouped: dict[str, list] = defaultdict(list)
    for se, skill, ev, repo in rows:
        grouped[skill.canonical_name].append((se, skill, ev, repo))

    skills: list[SkillOut] = []
    for name, items in grouped.items():
        repos = sorted({repo.full_name for _, _, _, repo in items})
        status = (
            "demonstrated" if any(se.status == "demonstrated" for se, *_ in items) else "detected"
        )
        items.sort(
            key=lambda t: (t[0].status != "demonstrated", -t[0].confidence, t[2].source_path)
        )
        evidence = [
            EvidenceOut(
                id=ev.id, repository=repo.full_name, path=ev.source_path, line_start=ev.line_start,
                line_end=ev.line_end, evidence_type=ev.evidence_type, permalink=ev.permalink,
                excerpt=ev.excerpt, status=se.status, extractor=se.extractor,
                rationale=se.rationale, confidence=se.confidence,
            )
            for se, _, ev, repo in items[:MAX_EVIDENCE_PER_SKILL]
        ]  # fmt: skip
        skills.append(
            SkillOut(
                name=name, category=items[0][1].category, status=status,
                confidence=skill_confidence([se.confidence for se, *_ in items], len(repos)),
                repositories=repos, evidence=evidence,
            )
        )  # fmt: skip
    skills.sort(key=lambda s: (-s.confidence, s.name.lower()))

    repositories = db.scalars(
        select(Repository)
        .where(Repository.candidate_id == candidate.id)
        .order_by(Repository.pushed_at.desc())
    ).all()
    return ProfileOut(
        github_login=candidate.github_login,
        repositories=[
            RepositoryOut(
                full_name=r.full_name,
                html_url=r.html_url,
                summary=r.summary,
                primary_language=r.primary_language,
                analysed_commit_sha=r.analysed_commit_sha,
                analysed_at=r.analysed_at,
            )
            for r in repositories
        ],  # fmt: skip
        demonstrated=[s for s in skills if s.status == "demonstrated"],
        detected=[s for s in skills if s.status == "detected"],
        ai_reading=ai_still_reading(db, candidate),
    )
