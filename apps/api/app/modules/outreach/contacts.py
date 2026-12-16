"""Who to write to about a job, from free and public sources only, in order of trust:

1. posting  addresses the company printed in the job post for applicants (careers@...).
2. github   people who show their membership of the company's GitHub org *and* chose to
            publish an email on their profile. Only addresses on the company's domain are
            shown; for a personal address, an unverified guess at the work address instead.
3. pattern  common address formats for a name the user typed, at the company's domain.
            Unverified guesses, labelled as such; personal inboxes (gmail...) never.

Paid people-search APIs (Apollo, Hunter, Monid, treg.to...) would add reach and
verification; they are deliberately not used, so the app stays free to run.
"""

import logging
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse

from app.integrations.github.client import GitHubClient, GitHubError
from app.models.job import Job

logger = logging.getLogger(__name__)

_EMAIL = re.compile(r"(?<![\w.+-])([A-Za-z0-9][\w.+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
_URL = re.compile(r"https?://[^\s)\"'<>]+")
_RECRUITING_LOCAL = re.compile(r"careers?|jobs?|recruit|talent|hiring|hr\b|people|apply", re.I)
_LEADERSHIP = re.compile(r"\b(?:co-?founder|founder|ceo|cto|coo|vp|head of|director)\b", re.I)
_RECRUITING = re.compile(r"\b(?:recruit\w*|talent|hiring|people ops|hr)\b", re.I)
_ENGINEERING = re.compile(r"\b(?:engineer\w*|developer|sre|architect|programmer)\b", re.I)

# Hosts that are never the company's own domain.
_NOT_COMPANY = (
    "greenhouse.io", "lever.co", "linkedin.com", "twitter.com", "x.com", "facebook.com",
    "instagram.com", "youtube.com", "github.com", "glassdoor.com", "google.com", "medium.com",
    "workday.com", "myworkdayjobs.com", "ashbyhq.com", "notion.site", "bit.ly", "t.co",
    "eeoc.gov", "dol.gov", "wikipedia.org", "apple.com", "microsoft.com",
)  # fmt: skip
PERSONAL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com",
    "icloud.com", "proton.me", "protonmail.com", "aol.com", "rediffmail.com", "yandex.com",
}  # fmt: skip


@dataclass
class Contact:
    name: str | None
    email: str
    role: str  # recruiting | leadership | engineering | unknown
    source: str  # posting | github | pattern
    source_url: str | None
    verified: bool  # True only when the address was published by its owner or the company
    note: str


def _role_from_text(text: str) -> str:
    if _LEADERSHIP.search(text):
        return "leadership"
    if _RECRUITING.search(text):
        return "recruiting"
    if _ENGINEERING.search(text):
        return "engineering"
    return "unknown"


def emails_in_posting(text: str, company: str) -> list[Contact]:
    seen: dict[str, Contact] = {}
    for m in _EMAIL.finditer(text):
        email = m.group(1).rstrip(".").lower()
        if email in seen or "@@" in email:
            continue
        local = email.split("@")[0]
        role = "recruiting" if _RECRUITING_LOCAL.search(local) else "unknown"
        seen[email] = Contact(
            None, email, role, "posting", None, True,
            f"Published in {company}'s job post for applicants.",
        )  # fmt: skip
    return list(seen.values())


def _host(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if not host or "." not in host:
        return None
    if any(host == bad or host.endswith("." + bad) for bad in _NOT_COMPANY):
        return None
    return host


def company_domains(job: Job, configured: str | None) -> list[str]:
    """Configured domain first, then hosts linked from the post, most linked first."""
    counts: dict[str, int] = {}
    for url in _URL.findall(job.description or ""):
        host = _host(url)
        if host:
            counts[host] = counts.get(host, 0) + 1
    found = sorted(counts, key=lambda h: (-counts[h], h))
    ordered = ([configured.lower()] if configured else []) + found
    return list(dict.fromkeys(ordered))[:3]


def _ascii_name(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain.lower())


def email_patterns(first: str, last: str, domain: str) -> list[Contact]:
    domain = domain.lower().strip()
    f, la = _ascii_name(first), _ascii_name(last)
    if not f or domain in PERSONAL_DOMAINS or "." not in domain:
        return []
    locals_ = [f, f"{f}.{la}", f"{f[0]}{la}", f"{f}{la}", f"{f}_{la}", f"{f}{la[:1]}"]
    if not la:
        locals_ = [f]
    name = f"{first.strip()} {last.strip()}".strip()
    return [
        Contact(
            name,
            f"{local}@{domain}",
            "unknown",
            "pattern",
            None,
            False,
            "A common address format, not verified. It may bounce: prefer a published "
            "address, or confirm it another way before sending.",
        )  # fmt: skip
        for local in dict.fromkeys(locals_)
    ]


def github_people(gh: GitHubClient, org: str, limit: int = 15) -> list[Contact]:
    people: list[Contact] = []
    try:
        logins = gh.org_public_members(org, limit=limit)
    except GitHubError:
        logger.info("no public members for GitHub org %s", org)
        return []
    for login in logins:
        try:
            user = gh.user(login)
        except GitHubError:
            continue
        email = (user.get("email") or "").strip().lower()
        if not email or email.endswith("noreply.github.com"):
            continue  # only people who chose to publish an address
        bio = " ".join(str(user.get(k) or "") for k in ("bio", "company"))
        people.append(Contact(
            user.get("name") or login, email, _role_from_text(bio), "github",
            user.get("html_url") or f"https://github.com/{login}", True,
            f"Public member of the {org} GitHub org; email published on their profile.",
        ))  # fmt: skip
    order = {"leadership": 0, "recruiting": 1, "engineering": 2, "unknown": 3}
    people.sort(key=lambda c: order[c.role])
    return people


def _on_domain(email: str, domains: list[str]) -> bool:
    host = email.rsplit("@", 1)[-1]
    return any(host == d or host.endswith("." + d) for d in domains)


def work_contacts(people: list[Contact], domains: list[str], max_guesses: int = 3) -> list[Contact]:
    """Keep GitHub people whose published address is on the company's domain. For the rest,
    the address they published is personal, so it is never shown: offer instead an unverified
    guess at their work address (first.last@company), linked to their public profile."""
    if not domains:
        return []
    work = [p for p in people if _on_domain(p.email, domains)]
    guesses: list[Contact] = []
    for p in people:
        if len(guesses) >= max_guesses:
            break
        if _on_domain(p.email, domains) or not p.name:
            continue
        parts = p.name.split()
        first, last = _ascii_name(parts[0]), _ascii_name(parts[-1]) if len(parts) > 1 else ""
        if not first or not last:
            continue
        guesses.append(Contact(
            p.name, f"{first}.{last}@{domains[0]}", p.role, "github", p.source_url, False,
            "A guess at their work address, not verified: they are a public member of the "
            "company's GitHub org, but the address on their profile is personal, so it is "
            "not used. Check their profile before writing.",
        ))  # fmt: skip
    return work + guesses


# GitHub lookups cost one request per member, so cache each org's result for a day. Public
# membership changes rarely, and this keeps a shared token far from its hourly limit.
CACHE_SECONDS = 24 * 3600
_cache: dict[str, tuple[float, list[Contact]]] = {}
_cache_lock = threading.Lock()


def cached_github_people(gh: GitHubClient, org: str, limit: int = 15) -> list[Contact]:
    key = org.lower()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
    people = github_people(gh, org, limit)
    with _cache_lock:
        _cache[key] = (time.monotonic(), people)
    return people


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
