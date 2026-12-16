# The whole app in one image: the web app is built with Bun, then served by the API.
# Used for the live deployment (Render, render.yaml); runs anywhere that runs Docker:
#   docker build -t skillproof .  &&  docker run -p 10000:10000 -e DATABASE_URL=... skillproof
# (apps/api/Dockerfile is the API alone, for local `docker compose --profile full`.)

FROM node:22-bookworm-slim AS web
RUN npm install -g bun@1.4.4 --no-audit --no-fund
WORKDIR /repo
# Workspace manifests first (cached install layer), then the sources the web app needs.
COPY package.json bun.lock turbo.json ./
COPY apps/web/package.json apps/web/
COPY apps/api/package.json apps/api/
COPY packages/api-types/package.json packages/api-types/
RUN bun install --frozen-lockfile
COPY packages/ packages/
COPY apps/web/ apps/web/
RUN cd apps/web && bun run build

FROM python:3.13.18-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /bin/uv
WORKDIR /srv/apps/api
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/api/ ./
RUN uv sync --frozen --no-dev
COPY data/sources/ /srv/data/sources/
COPY --from=web /repo/apps/web/dist /srv/apps/web/dist

RUN useradd --create-home --uid 1000 appuser
USER appuser
# Download the embedding model at build time, so the container starts fast.
RUN uv run --no-sync python -c "from app.ai.embeddings.embedder import get_embedder; get_embedder()"

# Public deployment: serve the web app, limit shared quota per visitor, trust the host's proxy.
# Limits are counted in Postgres, so they survive the free instance sleeping and hold across
# instances if the service is ever scaled out.
ENV APP_ENV=production \
    STATIC_DIR=/srv/apps/web/dist \
    RATE_LIMITS=true \
    RATE_LIMIT_BACKEND=postgres \
    TRUST_PROXY_HEADERS=true \
    PORT=10000
# Fit a free 512 MB instance (measured: 316 MB idle, 457 MB peak under bursts of 60 requests):
# one malloc arena (threads otherwise each grow their own), no ONNX memory arena, one ONNX
# thread, one ranking at a time, at most 8 requests in flight.
ENV MALLOC_ARENA_MAX=1 \
    MALLOC_TRIM_THRESHOLD_=65536 \
    MALLOC_MMAP_THRESHOLD_=65536 \
    EMBEDDING_THREADS=1 \
    EMBEDDING_LOW_MEMORY=true \
    MATCHING_CONCURRENCY=1 \
    MAX_THREADS=8
EXPOSE 10000
CMD ["sh", "-c", "uv run --no-sync alembic upgrade head && uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
