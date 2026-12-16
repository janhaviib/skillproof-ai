"""GitHub profile -> evidence-backed skills.

Per repository:
  1. pin the latest commit SHA, list the file tree (2 GitHub API calls)
  2. pick a small, high-signal set of files and download them (raw host, no API cost)
  3. redact secrets
  4. deterministic rules on manifests/configs  -> "detected" skills
  5. optional LLM extraction over the same files -> "detected"/"demonstrated" skills,
     every citation verified against the real file before it is kept
  6. store evidence (path + lines + commit + excerpt) and skill links with a confidence
     computed by code

One failing repository never fails the whole run (same isolation rule as job ingestion).
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.github.client import GitHubClient, RepoInfo, permalink
from app.integrations.llm.base import LLMClient, LLMError
from app.models.profile import (
    AnalysisRun,
    Candidate,
    Repository,
    RepositoryEvidence,
    Skill,
    SkillEvidence,
)
from app.modules.developer_intelligence.extraction import PROMPT_VERSION, SentFile, extract_skills
from app.modules.developer_intelligence.files import language_mix, redact_secrets, select_files
from app.modules.developer_intelligence.manifests import findings_for_file
from app.modules.skill_evidence.catalogue import (
    EXTENSION_LANGUAGES,
    canonical_skill,
    skill_category,
)

logger = logging.getLogger(__name__)

EXCERPT_CHARS = 500

# Confidence of a single piece of evidence. Set by code from the *kind* of evidence, never by
# the model: a dependency line proves less than a test that exercises the technology.
CONFIDENCE = {
    ("rules", "detected"): 0.40,
    ("rules", "language"): 0.50,
    ("llm", "detected"): 0.40,
    ("llm", "demonstrated", "source_code"): 0.75,
    ("llm", "demonstrated", "test"): 0.80,
}


@dataclass
class Claim:
    skill: str
    category: str
    status: str
    extractor: str
    file: SentFile
    line_start: int
    line_end: int
    rationale: str
    confidence: float


@dataclass
class RepoOutcome:
    full_name: str
    status: str = "succeeded"
    files_sent: int = 0
    bytes_sent: int = 0
    rule_claims: int = 0
    llm_claims: int = 0
    citations_total: int = 0
    citations_dropped: int = 0
    drop_reasons: list[str] = field(default_factory=list)
    error: str | None = None


def get_or_create_candidate(db: Session, login: str) -> Candidate:
    login = login.strip().lower()
    candidate = db.scalar(select(Candidate).where(Candidate.github_login == login))
    if candidate is None:
        candidate = Candidate(github_login=login)
        db.add(candidate)
        db.flush()
    return candidate


def choose_repos(
    gh: GitHubClient, login: str, explicit: list[str] | None, max_repos: int
) -> list[RepoInfo]:
    if explicit:
        return [gh.get_repo(name) for name in explicit[:max_repos]]
    repos = [r for r in gh.list_public_repos(login) if not r.fork and not r.archived]
    repos.sort(key=lambda r: r.pushed_at or datetime.min.replace(tzinfo=UTC), reverse=True)
    return repos[:max_repos]


def collect_files(
    gh: GitHubClient, repo: RepoInfo, sha: str
) -> tuple[list[SentFile], dict[str, int]]:
    settings = get_settings()
    tree, truncated = gh.tree(repo, sha)
    if truncated:
        logger.info(
            "tree truncated by GitHub; analysing a partial file list",
            extra={"repo": repo.full_name},
        )
    selected = select_files(
        tree, settings.analysis_max_source_files, settings.analysis_max_file_bytes
    )
    files: list[SentFile] = []
    total = 0
    for sel in selected:
        text = gh.file_text(repo, sha, sel.path)
        if not text or not text.strip():
            continue
        if total + len(text) > settings.analysis_max_total_bytes:
            continue  # budget per repo caps LLM cost; configs come first so they always fit
        total += len(text)
        text = redact_secrets(text)
        files.append(SentFile(len(files) + 1, sel.path, sel.kind, text, len(text.splitlines())))
    return files, language_mix(tree)


def rule_claims(files: list[SentFile]) -> list[Claim]:
    claims: list[Claim] = []
    for f in files:
        for finding in findings_for_file(f.path, f.kind, f.text):
            start = finding.line_start or 1
            end = finding.line_end or min(f.line_count, start + 9)
            claims.append(
                Claim(finding.skill, skill_category(finding.skill, "tool"), "detected", "rules",
                      f, start, end, finding.reason, CONFIDENCE[("rules", "detected")])
            )  # fmt: skip
    # Languages: the first selected source file of each language is the evidence.
    # Prefer application code over tests as the example of a language.
    code = sorted(
        (f for f in files if f.kind in ("source_code", "test")), key=lambda f: f.kind == "test"
    )
    seen: set[str] = set()
    for f in code:
        lang = EXTENSION_LANGUAGES.get(PurePosixPath(f.path).suffix)
        if lang and lang not in seen and f.line_count >= 10:
            seen.add(lang)
            claims.append(
                Claim(lang, "language", "detected", "rules", f, 1, min(f.line_count, 15),
                      f"{lang} source file", CONFIDENCE[("rules", "language")])
            )  # fmt: skip
    return claims


def llm_claims(
    llm: LLMClient, repo: RepoInfo, files: list[SentFile], outcome: RepoOutcome
) -> tuple[list[Claim], str | None, tuple[int, int]]:
    result = extract_skills(llm, repo.full_name, repo.description, files)
    outcome.citations_total = result.citations_total
    outcome.citations_dropped = result.citations_dropped
    outcome.drop_reasons = result.drop_reasons
    claims: list[Claim] = []
    for skill in result.skills:
        name = canonical_skill(skill.name)
        category = skill_category(name, skill.category)
        for f, start, end, reason in skill.citations:
            if skill.status == "demonstrated":
                conf = CONFIDENCE[
                    ("llm", "demonstrated", "test" if f.kind == "test" else "source_code")
                ]
            else:
                conf = CONFIDENCE[("llm", "detected")]
            claims.append(Claim(name, category, skill.status, "llm", f, start, end, reason, conf))
    return claims, result.summary, (result.usage.input_tokens, result.usage.output_tokens)


def _excerpt(f: SentFile, start: int, end: int) -> str:
    text = "\n".join(f.text.splitlines()[start - 1 : end])
    return text if len(text) <= EXCERPT_CHARS else text[: EXCERPT_CHARS - 1] + "…"


def _skill_id(db: Session, name: str, category: str) -> uuid.UUID:
    stmt = (
        insert(Skill)
        .values(id=uuid.uuid4(), canonical_name=name, category=category)
        .on_conflict_do_nothing(index_elements=["canonical_name"])
    )
    db.execute(stmt)
    return db.scalars(select(Skill.id).where(Skill.canonical_name == name)).one()


def store_repo(
    db: Session,
    run: AnalysisRun,
    candidate: Candidate,
    repo: RepoInfo,
    sha: str,
    mix: dict[str, int],
    summary: str | None,
    claims: list[Claim],
) -> None:
    row = db.scalar(select(Repository).where(Repository.github_repo_id == repo.github_id))
    if row is None:
        row = Repository(github_repo_id=repo.github_id, candidate_id=candidate.id)
        db.add(row)
    row.candidate_id = candidate.id
    row.full_name = repo.full_name
    row.html_url = repo.html_url
    row.description = repo.description
    row.primary_language = repo.primary_language
    row.stars = repo.stars
    row.pushed_at = repo.pushed_at
    row.analysed_commit_sha = sha
    row.summary = summary
    row.language_mix = mix
    row.analysed_at = datetime.now(UTC)
    db.flush()

    # Re-analysis replaces this repo's evidence (and, by cascade, its skill links).
    db.execute(delete(RepositoryEvidence).where(RepositoryEvidence.repository_id == row.id))

    evidence_ids: dict[tuple[str, int, int], uuid.UUID] = {}
    links: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for c in claims:
        key = (c.file.path, c.line_start, c.line_end)
        if key not in evidence_ids:
            ev = RepositoryEvidence(
                repository_id=row.id,
                evidence_type=c.file.kind,
                commit_sha=sha,
                source_path=c.file.path,
                line_start=c.line_start,
                line_end=c.line_end,
                excerpt=_excerpt(c.file, c.line_start, c.line_end),
                permalink=permalink(repo.full_name, sha, c.file.path, c.line_start, c.line_end),
            )
            db.add(ev)
            db.flush()
            evidence_ids[key] = ev.id
        skill_id = _skill_id(db, c.skill, c.category)
        link = (skill_id, evidence_ids[key])
        if link in links:
            continue  # rules and LLM can cite the same lines for the same skill; keep the first
        links.add(link)
        db.add(
            SkillEvidence(
                candidate_id=candidate.id, skill_id=skill_id, evidence_id=evidence_ids[key],
                analysis_run_id=run.id, status=c.status, extractor=c.extractor,
                rationale=c.rationale, confidence=c.confidence,
            )
        )  # fmt: skip
    db.flush()


def analyse_repo(
    db: Session,
    run: AnalysisRun,
    candidate: Candidate,
    gh: GitHubClient,
    llm: LLMClient | None,
    repo: RepoInfo,
) -> RepoOutcome:
    outcome = RepoOutcome(repo.full_name)
    sha = gh.latest_commit_sha(repo)
    files, mix = collect_files(gh, repo, sha)
    outcome.files_sent = len(files)
    outcome.bytes_sent = sum(len(f.text) for f in files)
    claims = rule_claims(files)
    outcome.rule_claims = len(claims)
    summary = None
    if llm is not None and files:
        try:
            more, summary, (tin, tout) = llm_claims(llm, repo, files, outcome)
            claims += more
            outcome.llm_claims = len(more)
            run.input_tokens += tin
            run.output_tokens += tout
        except LLMError as exc:
            # Keep the deterministic results; mark the repo partial rather than losing everything.
            outcome.status = "partial"
            outcome.error = f"{type(exc).__name__}: {exc}"
    store_repo(db, run, candidate, repo, sha, mix, summary, claims)
    return outcome


def run_analysis(
    db: Session,
    run_id: uuid.UUID,
    gh: GitHubClient,
    llm: LLMClient | None,
    repos: list[str] | None = None,
    max_repos: int | None = None,
) -> AnalysisRun:
    run = db.get(AnalysisRun, run_id)
    if run is None:
        raise ValueError(f"analysis run {run_id} not found")
    candidate = db.get(Candidate, run.candidate_id)
    assert candidate is not None
    run.status = "running"
    run.llm_model = llm.model if llm else None
    run.prompt_version = PROMPT_VERSION if llm else None
    db.commit()

    outcomes: list[RepoOutcome] = []
    try:
        chosen = choose_repos(
            gh, candidate.github_login, repos, max_repos or get_settings().analysis_max_repos
        )
    except Exception as exc:  # noqa: BLE001 - recorded on the run, never raised to the caller
        db.rollback()
        run.status = "failed"
        run.error_message = f"{type(exc).__name__}: {exc}"
        run.finished_at = datetime.now(UTC)
        db.commit()
        return run

    for repo in chosen:
        try:
            outcome = analyse_repo(db, run, candidate, gh, llm, repo)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - one bad repo must not sink the others
            db.rollback()
            logger.exception("repository analysis failed", extra={"repo": repo.full_name})
            outcome = RepoOutcome(
                repo.full_name, status="failed", error=f"{type(exc).__name__}: {exc}"
            )
        outcomes.append(outcome)

    ok = [o for o in outcomes if o.status == "succeeded"]
    if not outcomes:
        run.status, run.error_message = "failed", "no public, non-fork repositories to analyse"
    elif len(ok) == len(outcomes):
        run.status = "succeeded"
    elif any(o.status != "failed" for o in outcomes):
        run.status = "partial"
    else:
        run.status = "failed"
        run.error_message = outcomes[0].error
    run.stats = {"repositories": [o.__dict__ for o in outcomes]}
    run.finished_at = datetime.now(UTC)
    db.commit()
    return run
