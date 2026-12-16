"""Seed a small, fixed set of jobs: for end-to-end tests and trying the app offline.

uv run python -m app.seed_demo        (EMBEDDING_BACKEND=hashing: no model download)
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder, get_embedder
from app.db.session import SessionLocal
from app.integrations.job_sources.base import SourceJob
from app.modules.job_intelligence.embed import embed_pending
from app.modules.job_intelligence.ingest import BoardConfig, refresh_board
from app.modules.job_intelligence.skills import extract_pending

BOARD = BoardConfig(source="lever", slug="acme-demo", name="Acme Robotics", domain="acme.dev")
CONTACT = "\nQuestions about the role? Write to careers@acme.dev."
DEMO_JOBS: list[tuple[str, str]] = [
    ("Backend Engineer Intern",
     "Requirements:\nPython, FastAPI and PostgreSQL.\nNice to have:\n- Docker\n- Kubernetes"),
    ("Machine Learning Intern",
     "Requirements:\nPython, PyTorch and SQL.\nNice to have:\n- Kubernetes\n- LLMs"),
    ("Frontend Engineer Intern",
     "Requirements:\nReact and TypeScript.\nNice to have:\n- Tailwind CSS\n- Jest"),
    ("Data Engineer Intern",
     "Requirements:\nSQL, Python and Apache Spark.\nNice to have:\n- Airflow\n- Docker"),
    ("Platform Engineer Intern",
     "Requirements:\nDocker, Kubernetes and Linux.\nNice to have:\n- Go\n- Terraform"),
    ("Full Stack Engineer Intern",
     "Requirements:\nTypeScript, React, Node.js and PostgreSQL.\nNice to have:\n- GraphQL"),
]  # fmt: skip


class _Fixed:
    name = "lever"

    def fetch_jobs(self, company_slug: str, company_name: str) -> list[SourceJob]:
        now = datetime.now(UTC)
        return [
            SourceJob(
                source="lever",
                external_id=f"demo-{i}",
                company_slug=company_slug,
                company_name=company_name,
                title=title,
                description_html_or_text=body + CONTACT,
                source_url=f"https://jobs.lever.co/acme-demo/demo-{i}",
                location="Remote",
                posted_at=now - timedelta(days=2 * i),
            )
            for i, (title, body) in enumerate(DEMO_JOBS)
        ]


def seed(db: Session, embedder: Embedder) -> None:
    refresh_board(db, _Fixed(), BOARD)
    extract_pending(db)
    embed_pending(db, embedder)


if __name__ == "__main__":
    with SessionLocal() as session:
        seed(session, get_embedder())
    print(f"seeded {len(DEMO_JOBS)} demo jobs")
