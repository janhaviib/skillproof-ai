FROM python:3.13.18-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

# Install dependencies first (cached layer), then copy the code.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev

RUN useradd --create-home appuser
USER appuser
# Download the embedding model at build time, so containers start fast and work offline.
RUN uv run --no-sync python -c "from app.ai.embeddings.embedder import get_embedder; get_embedder()"
EXPOSE 8000
# Apply migrations, then serve. PORT is set by most hosting platforms.
CMD ["sh", "-c", "uv run --no-sync alembic upgrade head && uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
