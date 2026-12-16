# The whole app in one image: the web app is built with Node, then served by the API.
# Used for the live deployment (Hugging Face Spaces); runs anywhere that runs Docker:
#   docker build -t skillproof .  &&  docker run -p 7860:7860 -e DATABASE_URL=... skillproof
# (backend/Dockerfile is the API alone, for local `docker compose --profile full`.)

FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13.18-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /bin/uv
WORKDIR /srv/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev
COPY data/sources/ /srv/data/sources/
COPY --from=web /web/dist /srv/frontend/dist

# Hugging Face runs containers as uid 1000.
RUN useradd --create-home --uid 1000 appuser
USER appuser
# Download the embedding model at build time, so the container starts fast.
RUN uv run --no-sync python -c "from app.ai.embeddings.embedder import get_embedder; get_embedder()"

# Public deployment: serve the web app, limit shared quota per visitor, trust the host's proxy.
ENV APP_ENV=production \
    STATIC_DIR=/srv/frontend/dist \
    RATE_LIMITS=true \
    TRUST_PROXY_HEADERS=true \
    PORT=7860
EXPOSE 7860
CMD ["sh", "-c", "uv run --no-sync alembic upgrade head && uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
