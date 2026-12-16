# VS Code setup (Windows)

About 30 minutes, one time.

## 1. Install the tools

Run these in **PowerShell** (winget ships with Windows 10/11):

```powershell
winget install --id Git.Git -e
winget install --id Microsoft.VisualStudioCode -e
winget install --id Docker.DockerDesktop -e
winget install --id astral-sh.uv -e
```

Then:
- **Restart your computer.** Docker Desktop needs this the first time, to finish setting up WSL 2.
- Open **Docker Desktop** once and wait for "Engine running".
- Open a new PowerShell and check: `git --version`, `uv --version`, `docker --version`.

Tell Git who you are (this goes into your commits):

```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global core.autocrlf input
```

## 2. Clone and open the project

```powershell
cd $HOME\Documents
git clone https://github.com/janhaviib/skillproof-ai.git
cd skillproof-ai
code .
```

When VS Code asks **"Do you trust the authors?"**, click Yes.

## 3. Install the extensions

VS Code shows **"This workspace has extension recommendations"**. Click **Install All**.
(Or open the Extensions panel and type `@recommended`.) They come from `.vscode/extensions.json`:

| Extension | What it does for this project |
|---|---|
| Python + Pylance | Autocomplete, go-to-definition, type hints |
| Python Debugger | Breakpoints in the API and CLIs (F5) |
| Ruff | Lints and formats on every save |
| Mypy Type Checker | Shows type errors as you type |
| Container Tools | See and manage the Postgres container |
| PostgreSQL (Microsoft) | Browse tables and run SQL inside VS Code |
| REST Client | Send API requests from `backend/api.http` |
| Even Better TOML, YAML | Syntax checks for `pyproject.toml`, CI and Compose files |
| GitHub Actions | See CI results inside VS Code |
| GitLens | Who changed what, and when |
| Claude Code | Work with Claude in the editor |

## 4. First run

Open the terminal in VS Code (**Ctrl + `**) and run:

```powershell
Copy-Item .env.example .env
docker compose up -d
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.ingest_cli --embed
```

The last command pulls ~5,300 jobs (about 20 seconds), then downloads the embedding model
(~67 MB, once) and embeds every job. That takes about 5–10 minutes on a laptop, and only the
first time. Later runs embed only new or changed jobs.

Then pick the Python interpreter: **Ctrl+Shift+P → "Python: Select Interpreter"** →
choose `backend\.venv`.

## 5. Daily use

| To do this | Do this |
|---|---|
| Run the API with breakpoints | **F5** → "API (uvicorn, debug)" → open <http://localhost:8000/docs> |
| Try requests | Open `backend/api.http`, click **Send Request** |
| Run tests | Testing panel (flask icon) → ▶ Run All. Needs `docker compose up -d` first |
| Look at the database | PostgreSQL panel → add connection: localhost, 5432, user `skillproof`, password `skillproof`, db `skillproof` |
| Get my latest changes | Source Control panel → **…** → Pull, or `git pull` in the terminal |

## 6. Working together

I push each day's work to `main` on GitHub. Each day:
1. `git pull`
2. `cd backend; uv sync; uv run alembic upgrade head` (installs new dependencies and
   applies new database changes)
3. Read the new code and `docs/decisions.md`, run it, ask me about anything unclear.

If you change code yourself, commit and push it before I start the next day, so we don't
both edit the same files.

## Troubleshooting

| Problem | Fix |
|---|---|
| `docker compose up` fails | Is Docker Desktop running? Check for "Engine running". |
| Port 5432 already in use | Another Postgres is installed. Stop it in Services, or change the port in `docker-compose.yml` and `.env` |
| Tests fail with "connection refused" | `docker compose up -d` first |
| `uv` not found | Close and reopen the terminal after installing |
| Tests panel finds nothing | Select the interpreter (step 4), then Testing panel → refresh |
| `skillproof_test` database missing | The Postgres volume was created before Day 1's init script existed: `docker compose down -v` then `docker compose up -d` (this deletes local data; re-run ingestion) |
