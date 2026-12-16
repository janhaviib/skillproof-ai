"""What a resume shows: skills with the line that shows each, plus specific, checkable advice.

A resume is a claim, not proof, so its skills get less credit than code (see CREDIT in the
ranker). Within a resume, a skill used in an experience or project bullet ("described") is
worth more than one that only appears in a skills list ("listed"), which is also the advice
recruiters give: show, don't list.
"""

import re
from dataclasses import dataclass, field

from app.modules.matching.ranker import STATUS_ORDER, CandidateSkills, HeldSkill, Status
from app.modules.skill_evidence.catalogue import implied_skills
from app.modules.skill_evidence.text_matching import skills_in

Section = str  # summary|skills|experience|projects|education|certifications|other|header

_HEADINGS: dict[str, Section] = {
    "summary": "summary", "profile": "summary", "about": "summary", "about me": "summary",
    "objective": "summary", "professional summary": "summary",
    "skills": "skills", "technical skills": "skills", "core skills": "skills",
    "tech stack": "skills", "technologies": "skills", "tools": "skills",
    "skills & tools": "skills", "skills and tools": "skills", "key skills": "skills",
    "experience": "experience", "work experience": "experience", "employment": "experience",
    "professional experience": "experience", "internships": "experience",
    "internship": "experience", "work history": "experience",
    "projects": "projects", "personal projects": "projects", "academic projects": "projects",
    "selected projects": "projects", "open source": "projects", "side projects": "projects",
    "education": "education", "academics": "education",
    "certifications": "certifications", "certificates": "certifications",
    "courses": "certifications", "coursework": "certifications",
    "achievements": "other", "awards": "other", "publications": "other",
    "leadership": "other", "activities": "other", "extracurriculars": "other",
    "positions of responsibility": "other", "hackathons": "projects",
}  # fmt: skip
_USED_IN = {"experience", "projects"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
_GITHUB = re.compile(r"github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))(?![A-Za-z0-9-])", re.I)
_LINK = re.compile(r"(?:https?://|www\.|github\.com/|linkedin\.com/|gitlab\.com/)\S+", re.I)
_NUMBER = re.compile(r"\d")
_RESERVED_GITHUB = {"orgs", "features", "about", "topics", "sponsors", "settings", "login"}
MAX_QUOTE = 220


@dataclass
class ResumeSkill:
    name: str
    status: Status  # described | listed
    quote: str
    section: Section


@dataclass
class Check:
    id: str
    label: str
    ok: bool
    detail: str


@dataclass
class ResumeProfile:
    skills: list[ResumeSkill]
    sections: list[Section]
    github_login: str | None
    checks: list[Check]
    word_count: int
    summary: str  # experience and project lines, contact details removed: used for meaning
    extra: dict[str, int] = field(default_factory=dict)


def _heading(line: str) -> Section | None:
    key = line.strip().strip(":").strip().lower()
    key = re.sub(r"\s+", " ", key)
    if len(key) > 40:
        return None
    return _HEADINGS.get(key)


def _redact(line: str) -> str:
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", line))


def _is_bullet(line: str) -> bool:
    return len(line) >= 30 and not _heading(line)


def resume_profile(text: str) -> ResumeProfile:
    section: Section = "header"
    sections: list[Section] = []
    found: dict[str, ResumeSkill] = {}
    bullets: list[str] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        heading = _heading(line)
        if heading:
            section = heading
            if heading not in sections:
                sections.append(heading)
            continue
        if section in _USED_IN and _is_bullet(line):
            bullets.append(line)
        status: Status = "described" if section in _USED_IN else "listed"
        quote = _redact(line).lstrip("-*•·–▪◦ ").strip()[:MAX_QUOTE]
        for name in skills_in(line):
            current = found.get(name)
            if current is None or (current.status == "listed" and status == "described"):
                found[name] = ResumeSkill(name, status, quote, section)

    login = next(
        (m.group(1) for m in _GITHUB.finditer(text) if m.group(1).lower() not in _RESERVED_GITHUB),
        None,
    )
    words = len(text.split())
    skills = sorted(found.values(), key=lambda s: (STATUS_ORDER.index(s.status), s.name))
    summary = " ".join(_redact(b) for b in bullets)[:1500]
    return ResumeProfile(
        skills=skills,
        sections=sections,
        github_login=login,
        checks=_checks(text, sections, bullets, skills, words),
        word_count=words,
        summary=summary,
    )


def _checks(
    text: str,
    sections: list[Section],
    bullets: list[str],
    skills: list[ResumeSkill],
    words: int,
) -> list[Check]:
    with_numbers = [b for b in bullets if _NUMBER.search(b)]
    missing = [s for s in ("experience", "projects", "skills", "education") if s not in sections]
    has_work = "experience" in sections or "projects" in sections
    listed_only = [s.name for s in skills if s.status == "listed"]
    links = _LINK.findall(text)
    return [
        Check(
            "contact",
            "Contact details",
            bool(_EMAIL.search(text) or _PHONE.search(text)),
            "Found an email or phone number."
            if _EMAIL.search(text) or _PHONE.search(text)
            else "Add an email address at the top; recruiters and parsers look for one.",
        ),
        Check(
            "links",
            "Links to your work",
            bool(links),
            "Found links (GitHub, LinkedIn or a site)."
            if links
            else "Add your GitHub or portfolio link: it lets a reader check your claims.",
        ),
        Check(
            "sections",
            "Standard sections",
            has_work and "skills" in sections,
            "Has the sections parsers expect."
            if not missing
            else "Missing headings: " + ", ".join(missing).capitalize() + ". "
            "Use plain names like 'Experience' and 'Projects' so parsers find them.",
        ),
        Check(
            "numbers",
            "Measurable results",
            len(with_numbers) >= 2,
            f"{len(with_numbers)} of {len(bullets)} bullets have a number in them. "
            + (
                "Good."
                if len(with_numbers) >= 2
                else "Add scale or results: users, requests, %, time saved."
            ),
        ),
        Check(
            "length",
            "Length",
            150 <= words <= 1000,
            f"{words} words. "
            + (
                "A good length for one page."
                if 150 <= words <= 1000
                else "Too short to judge: aim for 300-700 words."
                if words < 150
                else "Long: keep it to one or two pages (under ~1,000 words)."
            ),
        ),
        Check(
            "show_dont_list",
            "Skills shown in context",
            len(listed_only) <= max(2, len(skills) // 2),
            (
                "Only listed, never used in a bullet: " + ", ".join(listed_only[:8]) + "."
                if listed_only
                else "Every skill appears in an experience or project bullet."
            ),
        ),
    ]


def candidate_from_resume(profile: ResumeProfile) -> CandidateSkills:
    held: dict[str, HeldSkill] = {
        s.name: HeldSkill(s.status, None, quote=s.quote) for s in profile.skills
    }
    for skill in profile.skills:
        if skill.status != "described":
            continue  # a bare list implies nothing further
        for implied in implied_skills(skill.name):
            if implied not in held or held[implied].status == "listed":
                held[implied] = HeldSkill("implied", None, via=skill.name, quote=skill.quote)
    ordered = sorted(held, key=lambda n: STATUS_ORDER.index(held[n].status))
    text = "Skills: " + ", ".join(ordered[:40])
    if profile.summary:
        text += ". Projects: " + profile.summary[:800]
    return CandidateSkills(profile.github_login or "resume", held, text)


def merge_candidates(github: CandidateSkills, resume: CandidateSkills) -> CandidateSkills:
    """Union of both; where both have a skill, the stronger claim wins (code beats resume)."""
    held = dict(resume.held)
    for name, skill in github.held.items():
        current = held.get(name)
        if current is None or STATUS_ORDER.index(skill.status) <= STATUS_ORDER.index(
            current.status
        ):
            held[name] = skill
    text = github.profile_text
    if ". Projects: " in resume.profile_text:
        text += " " + resume.profile_text.split(". Projects: ", 1)[1][:400]
    return CandidateSkills(github.login, held, text)
