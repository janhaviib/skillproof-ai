"""Deterministic skill detection from manifests and config files: no LLM involved.

Output status is always "detected": a dependency or a Dockerfile shows a technology is
*used*, not that the person can build with it. "Demonstrated" needs source-code evidence.
"""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.modules.skill_evidence.catalogue import PACKAGE_SKILLS


@dataclass
class RuleFinding:
    skill: str
    path: str
    line_start: int | None
    line_end: int | None
    reason: str


def _line_of(text: str, needle: str) -> int | None:
    pattern = re.compile(rf"(^|[\s\"'=\[,]){re.escape(needle)}([\s\"'=<>~!\[\],;:]|$)", re.I)
    for i, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            return i
    return None


def _normalize_pkg(name: str) -> str:
    return re.split(r"[\s\[<>=!~;@]", name.strip(), maxsplit=1)[0].lower().replace("_", "-")


def python_packages(path: str, text: str) -> list[str]:
    name = PurePosixPath(path).name
    if name == "pyproject.toml":
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return []
        deps = list(data.get("project", {}).get("dependencies", []))
        for group in (data.get("project", {}).get("optional-dependencies") or {}).values():
            deps += group
        for group in (data.get("dependency-groups") or {}).values():
            deps += [d for d in group if isinstance(d, str)]
        poetry = data.get("tool", {}).get("poetry", {})
        deps += list((poetry.get("dependencies") or {}).keys())
        deps += list((poetry.get("dev-dependencies") or {}).keys())
        return [_normalize_pkg(d) for d in deps]
    if name.startswith("requirements") or name == "Pipfile":
        return [
            _normalize_pkg(line)
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith(("#", "-", "["))
        ]
    if name == "setup.py":
        return [_normalize_pkg(m) for m in re.findall(r"['\"]([A-Za-z0-9_.\-\[\]]+)[<>=~!]", text)]
    return []


def node_packages(text: str) -> list[str]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    deps: list[str] = []
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        deps += list((data.get(key) or {}).keys())
    return [d.lower() for d in deps]


def findings_for_file(path: str, kind: str, text: str) -> list[RuleFinding]:
    name = PurePosixPath(path).name
    found: list[RuleFinding] = []

    if kind == "manifest":
        if name == "package.json":
            packages = node_packages(text)
        elif name in ("go.mod",):
            found.append(RuleFinding("Go", path, 1, 1, "Go module definition"))
            packages = []
        elif name == "Cargo.toml":
            found.append(RuleFinding("Rust", path, 1, 1, "Rust crate manifest"))
            packages = []
        elif name in ("pom.xml", "build.gradle", "build.gradle.kts"):
            found.append(RuleFinding("Java", path, 1, 1, f"{name} build file"))
            packages = []
            if "spring-boot" in text:
                sb_line = _line_of(text, "spring-boot-starter") or 1
                found.append(
                    RuleFinding("Spring Boot", path, sb_line, sb_line, "Spring Boot dependency")
                )
        else:
            packages = python_packages(path, text)
        seen: set[str] = set()
        for pkg in packages:
            skill = PACKAGE_SKILLS.get(pkg)
            if skill and skill not in seen:
                seen.add(skill)
                line = _line_of(text, pkg)
                found.append(RuleFinding(skill, path, line, line, f"dependency `{pkg}` in {name}"))

    elif kind == "deployment_config":
        if "compose" in name:
            found.append(RuleFinding("Docker Compose", path, 1, 1, "Compose file"))
            for service, skill in (
                ("postgres", "PostgreSQL"),
                ("redis", "Redis"),
                ("mongo", "MongoDB"),
            ):
                line = _line_of(text, service) or next(
                    (i for i, ln in enumerate(text.splitlines(), 1) if f"image: {service}" in ln),
                    None,
                )
                if line:
                    found.append(
                        RuleFinding(skill, path, line, line, f"{skill} service in Compose")
                    )
        else:
            first = next(
                (
                    i
                    for i, ln in enumerate(text.splitlines(), 1)
                    if ln.strip().upper().startswith("FROM")
                ),
                1,
            )
            found.append(RuleFinding("Docker", path, first, first, "Dockerfile"))

    elif kind == "workflow":
        found.append(RuleFinding("GitHub Actions", path, 1, None, "CI workflow"))

    return found
