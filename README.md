# SkillProof AI

An AI career agent for students and early-career developers. It reads your GitHub projects,
builds a skill profile where **every skill points to evidence in your code**, and matches you
to real, current jobs with **ranking you can inspect** ("matched because…, missing…").

> Status: **Day 1 of 7 complete.** Live job index + API. See [the plan](docs/plan.md).

## What works today

- **Live jobs index:** about 5,300 real postings from 22 company job boards (Greenhouse and
  Lever public APIs), including about 770 in India.
- **Incremental refresh:** re-running ingestion inserts new jobs, updates changed ones, expires
  removed ones, and skips unchanged ones. Only changed jobs get flagged for re-embedding.
  A full refresh of 5,300 jobs takes about 16 seconds.
- **Normalization:** deterministic rules extract work mode, employment type, experience
  level and years, and country. When a rule isn't confident it says `unknown` instead of guessing.
- **API:** browse and filter jobs with pagination; health and readiness checks.
- **Quality:** 54 tests (parsers tested on real API responses, ingestion tested on a real
  Postgres), ruff, mypy, and CI on every push.

## Architecture (so far)

```
companies.yaml ─▶ Greenhouse / Lever clients ─▶ normalize ─▶ upsert (content hash) ─▶ Postgres
                  (timeouts, bounded retries)   (rules)      new/changed/unchanged/expired   │
                                                                                            ▼
                                                              FastAPI  /api/v1/jobs  ◀── client
```

| Layer | Choice |
|---|---|
| API | FastAPI + Pydantic v2 |
| DB | PostgreSQL 18 + pgvector (SQLAlchemy 2, Alembic migrations) |
| Packaging | uv (`pyproject.toml` + `uv.lock`) |
| Quality | pytest, ruff, mypy, GitHub Actions |

Why these choices: [docs/decisions.md](docs/decisions.md).

## Run it locally (Windows PowerShell)

Prerequisites: [Docker Desktop](https://www.docker.com/products/docker-desktop/),
[uv](https://docs.astral.sh/uv/getting-started/installation/), Git.

```powershell
git clone https://github.com/janhaviib/skillproof-ai.git
cd skillproof-ai
Copy-Item .env.example .env
docker compose up -d                      # Postgres + pgvector
cd backend
uv sync                                   # install dependencies
uv run alembic upgrade head               # create tables
uv run python -m app.ingest_cli           # pull ~5,300 real jobs (about 20 s)
uv run uvicorn app.main:app --reload      # API at http://localhost:8000/docs
```

Try it: <http://localhost:8000/api/v1/jobs?country=India&employment_type=internship>

Run the checks:

```powershell
uv run pytest -q
uv run ruff check .
uv run mypy app
```

(On macOS/Linux, use `cp .env.example .env` instead of `Copy-Item`.)

## Project layout

```
backend/
  app/
    api/v1/                    HTTP routes (thin: validate, call, return)
    core/                      settings, JSON logging
    db/                        engine and sessions
    models/                    SQLAlchemy tables
    schemas/                   Pydantic request/response shapes
    repositories/              database queries
    integrations/job_sources/  Greenhouse and Lever API clients
    modules/job_intelligence/  normalization and ingestion logic
    ingest_cli.py              `python -m app.ingest_cli`
  migrations/                  Alembic
  tests/                       fixtures are real API responses
data/sources/companies.yaml    which job boards to index
docs/                          plan and design decisions
```

## Data sources

Jobs come only from the public, read-only job-board APIs that companies publish so their
openings can be listed: [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html)
and [Lever Postings API](https://github.com/lever/postings-api). There is no scraping. Every job keeps a
link to the original posting, and jobs removed from a board are marked expired.
