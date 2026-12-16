"""Text embeddings behind a small interface, so the model can be swapped or faked in tests.

Production uses fastembed (ONNX Runtime) instead of sentence-transformers. It runs the same
BAAI/bge-small-en-v1.5 model without PyTorch: the install is ~100 MB instead of ~1-2 GB, and the
API fits in a small cloud instance. See docs/decisions.md (D7).
"""

import hashlib
import logging
import math
import re
from functools import lru_cache
from typing import Any, Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    model_name: str
    dimensions: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        """Embed documents (job postings). Vectors are L2-normalized."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query. Vectors are L2-normalized."""
        ...


class FastEmbedEmbedder:
    def __init__(
        self,
        model_name: str,
        dimensions: int,
        query_prefix: str = "",
        batch_size: int = 64,
        cache_dir: str | None = None,
        threads: int | None = None,
        low_memory: bool = False,
    ) -> None:
        from fastembed import TextEmbedding  # imported here: heavy, and not needed by tests

        self.model_name = model_name
        self.dimensions = dimensions
        self.query_prefix = query_prefix
        self.batch_size = batch_size
        # low_memory: no ONNX Runtime memory arena (it holds on to peak memory between calls);
        # slightly slower per call, far smaller on a 512 MB host.
        extra: dict[str, Any] = {"enable_cpu_mem_arena": False} if low_memory else {}
        self._model = TextEmbedding(model_name, cache_dir=cache_dir, threads=threads, **extra)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.passage_embed(texts, batch_size=self.batch_size)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = next(iter(self._model.query_embed(self.query_prefix + text)))
        return vector.tolist()  # type: ignore[no-any-return]


class HashingEmbedder:
    """Deterministic stand-in for tests and CI: no model download, instant.

    Each word is hashed into one of `dimensions` buckets, so texts sharing words get
    similar vectors. That is enough to test the search plumbing, not search quality.
    """

    def __init__(self, dimensions: int = 384, model_name: str = "test/hashing") -> None:
        self.model_name = model_name
        self.dimensions = dimensions

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dimensions
            vec[bucket] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


# Shown by /health/ready: "not loaded" | "loading" | "ready" | "failed: <reason>"
model_state = "not loaded"


def warm_up() -> None:
    """Load (and on first run, download) the model at startup instead of on the first search,
    so a failure shows up in the logs immediately rather than as a slow 500 later."""
    global model_state
    model_state = "loading"
    try:
        get_embedder().embed_query("warm up")
        model_state = "ready"
        logger.info("embedding model ready", extra={"model": get_settings().embedding_model})
    except Exception as exc:  # noqa: BLE001 - reported via /health/ready and the log
        model_state = f"failed: {type(exc).__name__}: {exc}"[:300]
        logger.exception("embedding model failed to load")


@lru_cache
def get_embedder() -> Embedder:
    """One model instance per process (loading takes ~1 s and ~100 MB of RAM)."""
    s = get_settings()
    if s.embedding_backend == "hashing":
        return HashingEmbedder(s.embedding_dimensions)
    return FastEmbedEmbedder(
        s.embedding_model,
        s.embedding_dimensions,
        query_prefix=s.embedding_query_prefix,
        batch_size=s.embedding_batch_size,
        cache_dir=str(s.embedding_cache_dir),
        threads=s.embedding_threads,
        low_memory=s.embedding_low_memory,
    )
