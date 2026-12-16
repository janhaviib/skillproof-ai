"""Turn a SourceJob into clean, filterable fields.

Everything here is deterministic rules, not an LLM: it is fast, free, testable and easy to
explain. The LLM is used later only where rules are weak (extracting required skills).
Each rule returns "unknown" / None when it is not confident, instead of guessing.
"""

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

from app.integrations.job_sources.base import SourceJob

INDIA_CITIES = (
    "india", "bengaluru", "bangalore", "gurugram", "gurgaon", "mumbai", "pune", "hyderabad",
    "chennai", "delhi", "noida", "kolkata", "ahmedabad", "jaipur", "kochi", "chandigarh",
)  # fmt: skip
# Matched as whole words, so "us" does not match inside "campus" and "in" is never used.
COUNTRY_WORDS = {
    "United States": (
        "united states", "usa", "us", "u.s.", "san francisco", "new york", "seattle", "chicago",
        "austin", "boston", "denver", "palo alto", "mountain view", "santa clara", "sunnyvale",
        "san jose", "los angeles", "bellevue", "washington, d.c.", "atlanta", "dallas",
        "california", "texas", "illinois", "colorado", "massachusetts", "virginia", "ca", "ny",
        "wa", "tx", "il", "co", "ma",
    ),
    "United Kingdom": ("united kingdom", "uk", "london", "england", "manchester", "edinburgh"),
    "Canada": ("canada", "toronto", "vancouver", "montreal", "ontario"),
    "Germany": ("germany", "berlin", "munich"),
    "Ireland": ("ireland", "dublin"),
    "Netherlands": ("netherlands", "amsterdam"),
    "France": ("france", "paris"),
    "Spain": ("spain", "barcelona", "madrid"),
    "Japan": ("japan", "jpn", "tokyo"),
    "South Korea": ("south korea", "korea", "seoul"),
    "Singapore": ("singapore",),
    "Australia": ("australia", "sydney", "melbourne"),
    "Mexico": ("mexico", "mexico city"),
    "Brazil": ("brazil", "sao paulo", "são paulo"),
}  # fmt: skip
_COUNTRY_PATTERNS = [
    (country, re.compile(r"(?<![a-z])(" + "|".join(map(re.escape, words)) + r")(?![a-z])"))
    for country, words in COUNTRY_WORDS.items()
]


class _TextExtractor(HTMLParser):
    BLOCK_TAGS = {"p", "br", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "ul", "ol"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(value: str) -> str:
    """Strip HTML to readable text. Handles double-escaped HTML (as Greenhouse sends)."""
    if "&lt;" in value:
        value = html.unescape(value)
    parser = _TextExtractor()
    parser.feed(value)
    text = html.unescape("".join(parser.parts)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def detect_work_mode(workplace_type: str | None, location: str | None, text: str) -> str:
    if workplace_type:
        label = workplace_type.lower().replace("_", "-")
        if label in ("remote", "hybrid"):
            return label
        if label in ("on-site", "onsite", "in-office"):
            return "onsite"
    loc = (location or "").lower()
    if "remote" in loc:
        return "remote"
    if "hybrid" in loc:
        return "hybrid"
    head = text[:1500].lower()  # the opening of a post usually states the work mode
    if re.search(r"\bhybrid\b", head):
        return "hybrid"
    if re.search(r"\b(fully remote|100% remote|remote-first|work from home)\b", head):
        return "remote"
    if location:
        return "onsite"
    return "unknown"


def detect_employment_type(title: str, commitment: str | None) -> str:
    combined = f"{title} {commitment or ''}".lower()
    if re.search(r"\b(intern|internship|trainee|apprentice)\b", combined):
        return "internship"
    if re.search(r"\b(contract|contractor|freelance|temporary)\b", combined):
        return "contract"
    if re.search(r"\bpart[- ]time\b", combined):
        return "part_time"
    if re.search(r"\bfull[- ]time\b|\bpermanent\b|\bregular\b", combined) or not commitment:
        return "full_time"
    return "unknown"


_YEARS = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(\d{1,2})?\s*\+?\s*years?", re.IGNORECASE
)


_SENIOR_TITLE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|head|director|manager|architect)\b"
)
# Numbered levels: "SDE-III", "Software Engineer 3" are senior; "SDE-1", "Engineer I" entry.
_ROLE = r"\b(?:sde|engineer|developer|analyst|scientist|swe)[\s,-]*"
_NUMBERED_SENIOR = re.compile(_ROLE + r"(?:iii|iv|3|4)\b")
_NUMBERED_ENTRY = re.compile(_ROLE + r"(?:i|1)\b")


def detect_experience(title: str, text: str) -> tuple[str, int | None, int | None]:
    """Return (level, min_years, max_years). Title keywords win over numbers in the body."""
    t = title.lower()
    min_y: int | None = None
    max_y: int | None = None
    # Look for "X years" / "X-Y years" / "X+ years" near the word "experience".
    for match in _YEARS.finditer(text):
        window = text[max(0, match.start() - 80) : match.end() + 80].lower()
        if "experience" in window:
            low = int(match.group(1))
            high = int(match.group(2)) if match.group(2) else None
            if low <= 30 and (high is None or low <= high <= 40):
                min_y, max_y = low, high
                break

    if re.search(r"\b(intern|internship|trainee)\b", t):
        level = "intern"
    elif re.search(r"\b(new grad|graduate|entry[- ]level|junior|jr\.?|associate)\b", t):
        level = "entry"
    elif _SENIOR_TITLE.search(t) or _NUMBERED_SENIOR.search(t):
        level = "senior"
    elif _NUMBERED_ENTRY.search(t):
        level = "entry"
    elif re.search(r"\b(intermediate|mid[- ]level)\b", t):
        level = "mid"
    elif min_y is not None:
        level = "entry" if min_y <= 1 else "mid" if min_y <= 4 else "senior"
    elif re.search(r"\b(ii|2)\b", t):
        level = "mid"
    else:
        level = "unknown"
    return level, min_y, max_y


def detect_country(location: str | None) -> str | None:
    """Best-effort country from a free-text location. None when unclear (e.g. "Hybrid")."""
    loc = (location or "").lower()
    if any(city in loc for city in INDIA_CITIES):
        return "India"
    matches = {country for country, pattern in _COUNTRY_PATTERNS if pattern.search(loc)}
    return matches.pop() if len(matches) == 1 else None  # several countries: don't pick one


def content_hash(*parts: str | None) -> str:
    """Stable fingerprint of the job's content: lets us skip unchanged jobs on refresh."""
    normalized = "\x1f".join(re.sub(r"\s+", " ", (p or "").strip().lower()) for p in parts)
    return hashlib.sha256(normalized.encode()).hexdigest()


@dataclass
class NormalizedJob:
    source: str
    external_id: str
    company_slug: str
    company_name: str
    title: str
    description: str
    source_url: str
    apply_url: str | None
    location: str | None
    country: str | None
    department: str | None
    work_mode: str
    employment_type: str
    experience_level: str
    experience_min_years: int | None
    experience_max_years: int | None
    posted_at: datetime | None
    content_hash: str
    raw: dict[str, Any]


def normalize(job: SourceJob) -> NormalizedJob:
    description = html_to_text(job.description_html_or_text)
    title = re.sub(r"\s+", " ", job.title).strip()
    location = re.sub(r"\s+", " ", job.location).strip() if job.location else None
    level, min_y, max_y = detect_experience(title, description)
    return NormalizedJob(
        source=job.source,
        external_id=job.external_id,
        company_slug=job.company_slug,
        company_name=job.company_name.strip(),
        title=title[:300],
        description=description,
        source_url=job.source_url,
        apply_url=job.apply_url,
        location=location[:300] if location else None,
        country=detect_country(location),
        department=job.department[:200] if job.department else None,
        work_mode=detect_work_mode(job.workplace_type, location, description),
        employment_type=detect_employment_type(title, job.commitment),
        experience_level=level,
        experience_min_years=min_y,
        experience_max_years=max_y,
        posted_at=job.posted_at,
        content_hash=content_hash(title, job.company_name, location, description),
        raw=job.raw,
    )
