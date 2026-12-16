"""Read-only GitHub client for public repositories.

Budget-aware: without a token GitHub allows 60 API requests per hour, so per repository we
make only 2 API calls (latest commit SHA, then the file tree at that commit). File contents
come from raw.githubusercontent.com, which doesn't count against that API limit.
Pinning everything to one commit SHA makes evidence links permanent: a link to
github.com/owner/repo/blob/<sha>/file#L10-L20 shows the analysed code even after new pushes.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"


class GitHubError(Exception):
    pass


class GitHubNotFound(GitHubError):
    pass


class GitHubRateLimited(GitHubError):
    pass


class GitHubEmptyRepo(GitHubError):
    """The repository has no commits yet (GitHub answers 409)."""


@dataclass
class RepoInfo:
    github_id: int
    owner: str
    name: str
    full_name: str
    html_url: str
    description: str | None
    default_branch: str
    primary_language: str | None
    stars: int
    fork: bool
    archived: bool
    pushed_at: datetime | None


@dataclass
class TreeEntry:
    path: str
    size: int


def _parse_repo(item: dict[str, Any]) -> RepoInfo:
    pushed = item.get("pushed_at")
    return RepoInfo(
        github_id=int(item["id"]),
        owner=item["owner"]["login"],
        name=item["name"],
        full_name=item["full_name"],
        html_url=item["html_url"],
        description=item.get("description"),
        default_branch=item.get("default_branch") or "main",
        primary_language=item.get("language"),
        stars=int(item.get("stargazers_count") or 0),
        fork=bool(item.get("fork")),
        archived=bool(item.get("archived")),
        pushed_at=datetime.fromisoformat(pushed.replace("Z", "+00:00")) if pushed else None,
    )


class GitHubClient:
    def __init__(self, client: httpx.Client, token: str | None = None) -> None:
        self.client = client
        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            self.headers["Authorization"] = f"Bearer {token}"

    def _get(
        self, url: str, *, params: dict[str, Any] | None = None, accept: str | None = None
    ) -> httpx.Response:
        headers = dict(self.headers)
        if accept:
            headers["Accept"] = accept
        resp = self.client.get(url, params=params, headers=headers)
        if resp.status_code == 404:
            raise GitHubNotFound(f"not found: {url}")
        if resp.status_code == 409:
            raise GitHubEmptyRepo(f"empty repository: {url}")
        if resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0":
            raise GitHubRateLimited(
                "GitHub API rate limit reached; set GITHUB_TOKEN to raise it from 60 to 5,000/hour"
            )
        if resp.status_code != 200:
            raise GitHubError(f"GitHub returned HTTP {resp.status_code} for {url}")
        return resp

    def org_public_members(self, org: str, limit: int = 30) -> list[str]:
        """Logins of people who chose to show their membership of `org`."""
        resp = self._get(f"{API}/orgs/{org}/public_members", params={"per_page": min(limit, 100)})
        return [m["login"] for m in resp.json()[:limit] if isinstance(m, dict) and "login" in m]

    def user(self, login: str) -> dict[str, Any]:
        """A public profile: name, public email (if the person published one), bio, links."""
        data = self._get(f"{API}/users/{login}").json()
        return data if isinstance(data, dict) else {}

    def list_public_repos(self, username: str) -> list[RepoInfo]:
        """The user's own public repos (not forks they made), most recently pushed first."""
        resp = self._get(
            f"{API}/users/{username}/repos",
            params={"type": "owner", "sort": "pushed", "per_page": 100},
        )
        return [_parse_repo(item) for item in resp.json()]

    def get_repo(self, full_name: str) -> RepoInfo:
        return _parse_repo(self._get(f"{API}/repos/{full_name}").json())

    def latest_commit_sha(self, repo: RepoInfo) -> str:
        resp = self._get(
            f"{API}/repos/{repo.full_name}/commits/{repo.default_branch}",
            accept="application/vnd.github.sha",
        )
        return resp.text.strip()

    def tree(self, repo: RepoInfo, sha: str) -> tuple[list[TreeEntry], bool]:
        """All files at a commit. Returns (entries, truncated): huge repos get a partial tree."""
        data = self._get(
            f"{API}/repos/{repo.full_name}/git/trees/{sha}", params={"recursive": "1"}
        ).json()
        entries = [
            TreeEntry(path=e["path"], size=int(e.get("size") or 0))
            for e in data.get("tree", [])
            if e.get("type") == "blob"
        ]
        return entries, bool(data.get("truncated"))

    def file_text(self, repo: RepoInfo, sha: str, path: str) -> str | None:
        """File contents as text, or None if it isn't valid UTF-8 (binary)."""
        resp = self.client.get(f"{RAW}/{repo.full_name}/{sha}/{path}")
        if resp.status_code != 200:
            logger.warning("could not fetch file", extra={"repo": repo.full_name, "path": path})
            return None
        try:
            return resp.content.decode("utf-8")
        except UnicodeDecodeError:
            return None


def permalink(
    full_name: str, sha: str, path: str, line_start: int | None, line_end: int | None
) -> str:
    url = f"https://github.com/{full_name}/blob/{sha}/{path}"
    if line_start:
        url += f"#L{line_start}" + (f"-L{line_end}" if line_end and line_end != line_start else "")
    return url
