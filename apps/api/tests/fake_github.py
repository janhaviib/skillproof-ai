"""An in-memory GitHub (API + raw host) served through httpx.MockTransport, and a scripted LLM."""

from collections.abc import Callable
from typing import Any

import httpx

from app.integrations.llm.base import LLMError, LLMResult, LLMUsage, T

SHA = "a" * 40
FAKE_KEY = "sk-ant-" + "x" * 30  # looks like an Anthropic key; must never leave the pipeline

MAIN_PY = f'''"""Todo API."""
from fastapi import FastAPI, HTTPException
from sqlalchemy import select

from app.db import Session, Todo

app = FastAPI()
API_KEY = "{FAKE_KEY}"


@app.get("/todos/{{todo_id}}")
def get_todo(todo_id: int) -> dict:
    with Session() as db:
        todo = db.scalar(select(Todo).where(Todo.id == todo_id))
        if todo is None:
            raise HTTPException(404)
        return {{"id": todo.id, "title": todo.title}}
'''

TEST_PY = """from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_missing_todo_returns_404() -> None:
    assert client.get("/todos/999").status_code == 404
"""

PYPROJECT = """[project]
name = "todo-api"
dependencies = [
    "fastapi>=0.110",
    "sqlalchemy>=2.0",
]

[dependency-groups]
dev = ["pytest>=8"]
"""

DOCKERFILE = "FROM python:3.13-slim\nCOPY . /app\nCMD uvicorn app.main:app\n"
WORKFLOW = "name: CI\non: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n"

FILES: dict[str, str] = {
    "pyproject.toml": PYPROJECT,
    "Dockerfile": DOCKERFILE,
    ".github/workflows/ci.yml": WORKFLOW,
    "app/main.py": MAIN_PY,
    "tests/test_main.py": TEST_PY,
    ".env": f"ANTHROPIC_API_KEY={FAKE_KEY}\n",  # must be skipped entirely
    "node_modules/left-pad/index.js": "module.exports = 1\n",  # vendored: skipped
}


def repo_json(name: str, repo_id: int, *, fork: bool = False) -> dict[str, Any]:
    return {
        "id": repo_id,
        "name": name,
        "full_name": f"octo/{name}",
        "owner": {"login": "octo"},
        "html_url": f"https://github.com/octo/{name}",
        "description": "A small todo API",
        "default_branch": "main",
        "language": "Python",
        "stargazers_count": 3,
        "fork": fork,
        "archived": False,
        "pushed_at": f"2026-11-{10 + repo_id % 10:02d}T10:00:00Z",
    }


class FakeGitHub:
    """Two repos: `todo-api` (works) and `broken` (tree request fails), plus a fork."""

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files = dict(files or FILES)
        self.requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url.startswith("https://api.github.com/users/octo/repos"):
            return httpx.Response(
                200,
                json=[
                    repo_json("todo-api", 1),
                    repo_json("broken", 2),
                    repo_json("forked-lib", 3, fork=True),
                ],
            )
        if url == "https://api.github.com/repos/octo/todo-api":
            return httpx.Response(200, json=repo_json("todo-api", 1))
        if url == "https://api.github.com/repos/octo/missing":
            return httpx.Response(404, json={"message": "Not Found"})
        if "/commits/main" in url:
            return httpx.Response(200, text=SHA)
        if url.startswith("https://api.github.com/repos/octo/broken/git/trees/"):
            return httpx.Response(500, json={"message": "boom"})
        if url.startswith("https://api.github.com/repos/octo/todo-api/git/trees/"):
            tree = [
                {"path": p, "type": "blob", "size": len(t.encode())} for p, t in self.files.items()
            ]
            return httpx.Response(200, json={"tree": tree, "truncated": False})
        prefix = f"https://raw.githubusercontent.com/octo/todo-api/{SHA}/"
        if url.startswith(prefix):
            path = url[len(prefix) :]
            if path in self.files:
                return httpx.Response(200, content=self.files[path].encode())
        return httpx.Response(404)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


class FakeLLM:
    """Returns a fixed answer built from the prompt, and records every prompt it was sent."""

    model = "fake-llm"

    def __init__(self, answer: Callable[[str], dict[str, Any]] | None = None, fail: bool = False):
        self.answer = answer
        self.fail = fail
        self.prompts: list[str] = []

    def extract(self, *, system: str, user: str, schema: type[T]) -> LLMResult[T]:
        self.prompts.append(user)
        if self.fail:
            raise LLMError("simulated outage")
        assert self.answer is not None
        return LLMResult(
            output=schema.model_validate(self.answer(user)),
            usage=LLMUsage(model=self.model, input_tokens=1000, output_tokens=200),
        )


def file_id(prompt: str, path: str) -> int:
    """Find the id the prompt gave a file, like the model would."""
    marker = f'path="{path}"'
    line = next(ln for ln in prompt.splitlines() if marker in ln)
    return int(line.split('id="')[1].split('"')[0])


def scripted_answer(prompt: str) -> dict[str, Any]:
    main = file_id(prompt, "app/main.py")
    test = file_id(prompt, "tests/test_main.py")
    docker = file_id(prompt, "Dockerfile")
    return {
        "summary": "A FastAPI todo service backed by SQLAlchemy.",
        "skills": [
            {  # good: real lines in a source file
                "name": "fastapi",  # lowercase on purpose: must be canonicalised to FastAPI
                "category": "framework",
                "status": "demonstrated",
                "evidence": [
                    {"file_id": main, "line_start": 11, "line_end": 17, "reason": "GET route"},
                    {"file_id": 99, "line_start": 1, "line_end": 2, "reason": "hallucinated file"},
                ],
            },
            {  # good: a test
                "name": "pytest",
                "category": "testing",
                "status": "demonstrated",
                "evidence": [
                    {"file_id": test, "line_start": 8, "line_end": 9, "reason": "API test"},
                ],
            },
            {  # claims "demonstrated" but cites only a Dockerfile -> downgraded to detected
                "name": "Docker",
                "category": "devops",
                "status": "demonstrated",
                "evidence": [
                    {"file_id": docker, "line_start": 1, "line_end": 3, "reason": "image"},
                ],
            },
            {  # every citation invalid -> the skill disappears
                "name": "Kubernetes",
                "category": "devops",
                "status": "demonstrated",
                "evidence": [
                    {"file_id": main, "line_start": 400, "line_end": 410, "reason": "made up"},
                ],
            },
        ],
    }
