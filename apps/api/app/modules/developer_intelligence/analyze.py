"""GitHub profile -> evidence-backed skills.

Two phases, so nobody waits on the slow part:
  A. every repository is fetched from GitHub in parallel and read by the rules (seconds);
     the results are stored and the run turns "enriching", so the app can open right away.
  B. the LLM reads one repository at a time (a free tier allows about one a minute); each
     repository's evidence is replaced with rules + LLM as soon as it finishes.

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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.github.client import GitHubClient, GitHubEmptyRepo, RepoInfo, permalink
from app.integrations.llm.base import LLMClient, LLMError, LLMInvalidOutput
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
# Parallel downloads per repository (raw.githubusercontent.com; no API quota is spent).
FILE_WORKERS = 8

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
    with ThreadPoolExecutor(max_workers=FILE_WORKERS) as pool:
        texts = list(pool.map(lambda sel: gh.file_text(repo, sha, sel.path), selected))
    files: list[SentFile] = []
    total = 0
    for sel, text in zip(selected, texts, strict=True):  # selection order: configs first
        if not text or not text.strip():
            continue
        if total + len(text) > settings.analysis_max_total_bytes:
            continue  # budget per repo caps LLM cost; configs come first so they always fit
        total += len(text)
        text = redact_secrets(text)
        files.append(SentFile(len(files) + 1, sel.path, sel.kind, text, len(text.splitlines())))
    return files, language_mix(tree)


@dataclass
class Fetched:
    """One repository as downloaded, before any database work."""

    repo: RepoInfo
    sha: str = ""
    files: list[SentFile] = field(default_factory=list)
    mix: dict[str, int] = field(default_factory=dict)
    empty: bool = False
    error: str | None = None


def fetch_repo(gh: GitHubClient, repo: RepoInfo) -> Fetched:
    """Network only (safe to run in a thread): pin the commit and download the files."""
    try:
        sha = gh.latest_commit_sha(repo)
        files, mix = collect_files(gh, repo, sha)
        return Fetched(repo, sha, files, mix)
    except GitHubEmptyRepo:
        return Fetched(repo, empty=True)
    except Exception as exc:  # noqa: BLE001 - one bad repo must not sink the others
        logger.exception("repository fetch failed", extra={"repo": repo.full_name})
        return Fetched(repo, error=f"{type(exc).__name__}: {exc}")


def fetch_all(gh: GitHubClient, repos: list[RepoInfo]) -> list[Fetched]:
    if not repos:
        return []
    with ThreadPoolExecutor(max_workers=len(repos)) as pool:
        return list(pool.map(lambda r: fetch_repo(gh, r), repos))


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


def fewer_files(files: list[SentFile]) -> list[SentFile] | None:
    """About half the text, keeping the selection order (configs first) and renumbering the
    ids the model cites. None when there is nothing left to drop."""
    if len(files) < 2:
        return None
    budget = sum(len(f.text) for f in files) // 2
    kept: list[SentFile] = []
    total = 0
    for f in files:
        if kept and total + len(f.text) > budget:
            continue
        total += len(f.text)
        kept.append(SentFile(len(kept) + 1, f.path, f.kind, f.text, f.line_count))
    return kept if len(kept) < len(files) else kept[:-1]


def llm_claims_fitting(
    llm: LLMClient, repo: RepoInfo, files: list[SentFile], outcome: RepoOutcome
) -> tuple[list[Claim], str | None, tuple[int, int]]:
    """The LLM pass; if its answer breaks off or isn't valid (on a free tier, usually for lack
    of room), try once more with about half the code."""
    try:
        return llm_claims(llm, repo, files, outcome)
    except LLMInvalidOutput:
        smaller = fewer_files(files)
        if smaller is None:
            raise
        logger.info(
            "answer cut off or invalid; reading fewer files",
            extra={"repo": repo.full_name, "files": len(smaller)},
        )
        return llm_claims(llm, repo, smaller, outcome)


def has_llm_evidence(db: Session, github_repo_id: int) -> bool:
    """Whether an earlier run stored LLM evidence for this repository."""
    return bool(
        db.scalar(
            select(
                exists()
                .where(SkillEvidence.evidence_id == RepositoryEvidence.id)
                .where(RepositoryEvidence.repository_id == Repository.id)
                .where(Repository.github_repo_id == github_repo_id)
                .where(SkillEvidence.extractor == "llm")
            )
        )
    )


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


def _set_stats(run: AnalysisRun, outcomes: list[RepoOutcome]) -> None:
    run.stats = {"repositories": [dict(o.__dict__) for o in outcomes]}


def _final_status(run: AnalysisRun, outcomes: list[RepoOutcome]) -> None:
    counted = [o for o in outcomes if o.status != "skipped"]  # empty repos don't count
    ok = [o for o in counted if o.status == "succeeded"]
    if not counted:
        run.status, run.error_message = "failed", "no public, non-fork repositories with code"
    elif len(ok) == len(counted):
        run.status = "succeeded"
    elif any(o.status != "failed" for o in counted):
        run.status = "partial"
    else:
        run.status = "failed"
        run.error_message = counted[0].error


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

    # Phase A: all repositories at once from GitHub, then the rules. Seconds, not minutes.
    outcomes: list[RepoOutcome] = []
    # (fetched, rule claims, outcome, whether the rule results are stored yet)
    pending: list[tuple[Fetched, list[Claim], RepoOutcome, bool]] = []
    for got in fetch_all(gh, chosen):
        outcome = RepoOutcome(got.repo.full_name)
        outcomes.append(outcome)
        if got.empty:
            outcome.status, outcome.error = "skipped", "empty repository"
            continue
        if got.error:
            outcome.status, outcome.error = "failed", got.error
            continue
        outcome.files_sent = len(got.files)
        outcome.bytes_sent = sum(len(f.text) for f in got.files)
        try:
            claims = rule_claims(got.files)
            outcome.rule_claims = len(claims)
            ai_next = llm is not None and bool(got.files)
            # On a re-read, keep the earlier AI evidence on screen until the new AI pass
            # replaces it; storing rules only now would briefly un-prove those skills.
            stored = not (ai_next and has_llm_evidence(db, got.repo.github_id))
            if stored:
                store_repo(db, run, candidate, got.repo, got.sha, got.mix, None, claims)
                db.commit()
        except Exception as exc:  # noqa: BLE001 - one bad repo must not sink the others
            db.rollback()
            logger.exception("repository analysis failed", extra={"repo": got.repo.full_name})
            outcome.status, outcome.error = "failed", f"{type(exc).__name__}: {exc}"
            continue
        if ai_next:
            outcome.status = "running"  # the LLM has yet to read it
            pending.append((got, claims, outcome, stored))

    if pending:
        # The app can open now: every repository shows rule results or its earlier ones.
        run.status = "enriching"
        _set_stats(run, outcomes)
        db.commit()

    # Phase B: the LLM, one repository at a time (the free tier's per-minute limit).
    for got, claims, outcome, stored in pending:
        assert llm is not None
        outcome.status = "succeeded"
        try:
            more, summary, (tin, tout) = llm_claims_fitting(llm, got.repo, got.files, outcome)
            outcome.llm_claims = len(more)
            run.input_tokens += tin
            run.output_tokens += tout
            store_repo(db, run, candidate, got.repo, got.sha, got.mix, summary, claims + more)
        except Exception as exc:  # noqa: BLE001 - one bad repo must not sink the others
            db.rollback()
            if not isinstance(exc, LLMError):
                logger.exception("LLM pass failed", extra={"repo": got.repo.full_name})
            # Keep the deterministic results: the repo is partial, not lost.
            outcome.status = "partial"
            outcome.error = f"{type(exc).__name__}: {exc}"
            if not stored:
                try:
                    store_repo(db, run, candidate, got.repo, got.sha, got.mix, None, claims)
                except Exception:  # noqa: BLE001
                    db.rollback()
                    logger.exception(
                        "storing rule results failed", extra={"repo": got.repo.full_name}
                    )
                    outcome.status = "failed"
        _set_stats(run, outcomes)
        db.commit()

    _final_status(run, outcomes)
    _set_stats(run, outcomes)
    run.finished_at = datetime.now(UTC)
    db.commit()
    return run
