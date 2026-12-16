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
| REST Client | Send API requests from `apps/api/api.http` |
| Even Better TOML, YAML | Syntax checks for `pyproject.toml`, CI and Compose files |
| GitHub Actions | See CI results inside VS Code |
| GitLens | Who changed what, and when |
| Claude Code | Work with Claude in the editor |

## 4. First run

Open the terminal in VS Code (**Ctrl + `**) and run:

```powershell
Copy-Item .env.example .env
docker compose up -d
cd apps/api
uv sync
uv run alembic upgrade head
uv run python -m app.ingest_cli --embed
```

The last command pulls ~5,300 jobs (about 20 seconds), then downloads the embedding model
(~67 MB, once) and embeds every job. That takes about 5–10 minutes on a laptop, and only the
first time. Later runs embed only new or changed jobs.

Then pick the Python interpreter: **Ctrl+Shift+P → "Python: Select Interpreter"** →
choose `apps\api\.venv`.

## 5. Daily use

| To do this | Do this |
|---|---|
| Run the API with breakpoints | **F5** (or **Fn + F5** on most laptops) → "API (uvicorn, debug)" → open <http://localhost:8000/docs>. F5 does nothing? See [When F5 doesn't work](#when-f5-doesnt-work) |
| Run the API without the debugger | Terminal: `cd apps/api` then `uv run uvicorn app.main:app --reload` |
| Build a skill profile | Terminal: `cd apps/api` then `uv run python -m app.analyze_cli janhaviib --repo janhaviib/skillproof-ai` (add `--no-llm` to run without an API key) |
| Try requests | Open `apps/api/api.http`, click **Send Request** |
| Run tests | Testing panel (flask icon) → ▶ Run All. Needs `docker compose up -d` first |
| Look at the database | PostgreSQL panel → add connection: localhost, 5432, user `skillproof`, password `skillproof`, db `skillproof` |
| Get my latest changes | Source Control panel → **…** → Pull, or `git pull` in the terminal |

## 6. Working together

I push each day's work to `main` on GitHub. Each day:
1. `git pull`
2. `cd apps/api; uv sync; uv run alembic upgrade head` (installs new dependencies and
   applies new database changes)
3. Read the new code and `docs/decisions.md`, run it, ask me about anything unclear.

If you change code yourself, commit and push it before I start the next day, so we don't
both edit the same files.

## When F5 doesn't work

On most laptops the F-keys are media keys by default (F5 may change brightness or do
nothing). Any of these does the same thing as F5:

1. **Fn + F5.** To make F1–F12 work without Fn, press **Fn + Esc** (Fn Lock) on most Lenovo,
   HP, Asus and Dell laptops, or switch "Action keys mode" off in the BIOS/UEFI settings.
2. **Menu:** Run → Start Debugging.
3. **Sidebar:** click the Run and Debug icon (the ▶ with a bug, or **Ctrl+Shift+D**), choose
   **API (uvicorn, debug)** in the dropdown at the top, then click the green ▶.
4. **Command Palette:** **Ctrl+Shift+P** → type `Debug: Select and Start Debugging` → pick
   **API (uvicorn, debug)**.
5. **Rebind it:** **Ctrl+K Ctrl+S** (Keyboard Shortcuts) → search `Start Debugging` →
   double-click it → press a free combination such as **Ctrl+Alt+D** → Enter.
6. **No debugger at all:** in the terminal, `cd apps/api` then
   `uv run uvicorn app.main:app --reload`. You lose breakpoints but the API runs the same,
   and `--reload` restarts it whenever you save a file.

If the dropdown in option 3 is empty or the debugger starts and stops at once: check the
interpreter is `apps\api\.venv` (step 4) and that the **Python Debugger** extension is
installed. The configurations live in `.vscode/launch.json`.

## Troubleshooting

| Problem | Fix |
|---|---|
| Something returns 500, or "nothing works" | Open <http://localhost:8000/api/v1/health/ready>. It checks the database, migrations, job and embedding counts and the model, and the `fix` list says exactly what to run. In development a 500 response also includes a `detail` field with the real error |
| `localhost:8000/api/v1` showed `Not Found` | That address had no page before; it now shows links. The interactive docs are at <http://localhost:8000/docs> |
| A search returns 500 with `column ... does not exist` | You pulled new code but didn't migrate: `cd apps/api` then `uv run alembic upgrade head` |
| The first search takes ~30 seconds | The embedding model (~67 MB) downloads once. It now loads when the API starts; watch for `embedding model ready` in the terminal |
| Terminal full of `GET /metrics 404` | Some other program on your laptop is polling port 8000 for metrics (often a monitoring tool or extension). Harmless; ignore it, or run the API on another port and change `@base` in `api.http` |
| `docker compose up` fails | Is Docker Desktop running? Check for "Engine running". |
| Port 5432 already in use | Another Postgres is installed. Stop it in Services, or use port 5433 (next row) |
| `no Groq API key` / agent answers 503 | Create a free key at <https://console.groq.com/keys> (no card) and put `LLM_API_KEY=...` in the repo-root `.env`. No account at all: `LLM_PROVIDER=ollama` (see `.env.example`) |
| `LLM rate-limited or busy, waiting` | Normal on Groq's free tier (8,000 tokens per minute). It waits and continues on its own; a long agent answer may take a minute |
| `request too large for the groq token budget` | The conversation grew past what one free request can hold. Type `quit` and start the chat again: that opens a new conversation, and remembered facts are kept |
| `password authentication failed for user "skillproof"` | The Postgres on port 5432 isn't the project's Docker one (often a PostgreSQL installed on Windows), or the Docker volume has an old password. Check who owns the port: `Get-NetTCPConnection -LocalPort 5432 -State Listen` then `Get-Process -Id <OwningProcess>`. If it's `postgres`, set `POSTGRES_PORT=5433` in the repo-root `.env`, change both URLs to `localhost:5433`, and run `docker compose up -d`. If it's Docker, reset the volume: `docker compose down -v` then `docker compose up -d` (deletes local data) |
| Tests fail with "connection refused" | `docker compose up -d` first |
| `uv` not found | Close and reopen the terminal after installing |
| Tests panel finds nothing | Select the interpreter (step 4), then Testing panel → refresh |
| `skillproof_test` database missing | The Postgres volume was created before Day 1's init script existed: `docker compose down -v` then `docker compose up -d` (this deletes local data; re-run ingestion) |
