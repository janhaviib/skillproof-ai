"""Decide which files of a repository to read, and prepare their text safely.

Rules (from the spec): never fetch binaries, secrets, build output, vendored code or large
files; read manifests and the README first; then a small, relevant sample of source code.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.integrations.github.client import TreeEntry
from app.modules.skill_evidence.catalogue import EXTENSION_LANGUAGES

SKIP_DIRS = {
    "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", "out", "target",
    ".next", ".nuxt", "vendor", "third_party", "site-packages", ".git", ".idea", ".vscode",
    "coverage", ".pytest_cache", ".mypy_cache", "bin", "obj", "Pods", ".gradle", "migrations",
}  # fmt: skip
SECRET_NAMES = re.compile(
    r"(^|/)(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|.*secret.*|.*credential.*|.*\.p12|.*\.keystore)$",
    re.IGNORECASE,
)
GENERATED = re.compile(r"(\.min\.(js|css)$|\.lock$|-lock\.json$|\.map$|\.pb\.go$|_pb2\.py$)")

MANIFEST_NAMES = {
    "pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.py", "Pipfile",
    "package.json", "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts",
    "Gemfile", "composer.json", "pubspec.yaml",
}  # fmt: skip
DEPLOY_NAMES = {
    "Dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
}
SOURCE_EXTENSIONS = set(EXTENSION_LANGUAGES) - {".ipynb", ".html", ".css", ".scss"}
TEST_PATTERN = re.compile(
    r"(^|/)(tests?|__tests__|spec)(/|$)|(^|/)test_[^/]+$|\.(test|spec)\.[jt]sx?$"
)
# Files whose names suggest the interesting parts of a project (routes, models, services...)
RELEVANT_NAME = re.compile(
    r"(main|app|server|api|routes?|views?|models?|schemas?|services?|controllers?|handlers?|"
    r"agent|pipeline|train|model|retriev|search|db|database|auth|index|utils?)",
    re.IGNORECASE,
)


@dataclass
class SelectedFile:
    path: str
    kind: str  # manifest | readme | deployment_config | workflow | source_code | test


def is_skipped(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        any(p in SKIP_DIRS for p in parts[:-1])
        or bool(SECRET_NAMES.search(path))
        or bool(GENERATED.search(path))
    )


def classify(path: str) -> str | None:
    name = PurePosixPath(path).name
    if name in MANIFEST_NAMES or re.fullmatch(r"requirements[-\w]*\.txt", name):
        return "manifest"
    if name.lower() in ("readme.md", "readme.rst", "readme.txt", "readme") and "/" not in path:
        return "readme"
    if name in DEPLOY_NAMES or name.startswith("Dockerfile"):
        return "deployment_config"
    if path.startswith(".github/workflows/") and name.endswith((".yml", ".yaml")):
        return "workflow"
    if PurePosixPath(path).suffix in SOURCE_EXTENSIONS:
        return "test" if TEST_PATTERN.search(path) else "source_code"
    return None


def select_files(
    tree: list[TreeEntry], max_source_files: int, max_file_bytes: int
) -> list[SelectedFile]:
    """All manifests/configs (cheap, high value) + the most relevant source and test files."""
    config: list[SelectedFile] = []
    candidates: list[tuple[float, SelectedFile]] = []
    for entry in tree:
        if is_skipped(entry.path) or entry.size > max_file_bytes or entry.size == 0:
            continue
        kind = classify(entry.path)
        if kind is None:
            continue
        if kind in ("manifest", "readme", "deployment_config", "workflow"):
            config.append(SelectedFile(entry.path, kind))
            continue
        depth = entry.path.count("/")
        score = 0.0
        score += 3 if RELEVANT_NAME.search(PurePosixPath(entry.path).stem) else 0
        score += 1 if kind == "test" else 0  # tests are strong evidence of engineering practice
        score += min(entry.size, 8000) / 4000  # tiny files rarely show much
        score -= depth * 0.3  # top-level code is usually the core of the project
        candidates.append((score, SelectedFile(entry.path, kind)))
    candidates.sort(key=lambda c: (-c[0], c[1].path))
    # Keep a few tests at most, so the sample is mostly the project's own code.
    picked: list[SelectedFile] = []
    tests = 0
    for _, f in candidates:
        if len(picked) >= max_source_files:
            break
        if f.kind == "test":
            if tests >= 2:
                continue
            tests += 1
        picked.append(f)
    return sorted(config, key=lambda f: f.path) + picked


def language_mix(tree: list[TreeEntry]) -> dict[str, int]:
    """Bytes per language across the repo (excluding skipped paths). Like GitHub's language bar."""
    mix: dict[str, int] = {}
    for entry in tree:
        if is_skipped(entry.path):
            continue
        lang = EXTENSION_LANGUAGES.get(PurePosixPath(entry.path).suffix)
        if lang:
            mix[lang] = mix.get(lang, 0) + entry.size
    return dict(sorted(mix.items(), key=lambda kv: -kv[1]))


_SECRET_VALUES = [
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{20,}|sk-ant-[A-Za-z0-9_\-]{20,})"),
    re.compile(r"\b(ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
    re.compile(r"\b(xox[abpr]-[A-Za-z0-9\-]{10,})"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]


def redact_secrets(text: str) -> str:
    """People do commit keys. Never forward them to an LLM or store them as evidence."""
    for pattern in _SECRET_VALUES:
        text = pattern.sub("[REDACTED]", text)
    return text


def number_lines(text: str) -> str:
    """Prefix line numbers so the LLM can cite exact lines (which we then verify)."""
    return "\n".join(f"{i:>4}| {line}" for i, line in enumerate(text.splitlines(), start=1))
