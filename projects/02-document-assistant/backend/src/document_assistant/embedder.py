"""Embedding clients (OpenRouter batch embedder and offline MockEmbedder)."""

import hashlib
import math
import re
import struct
from typing import Any, Protocol

from openai import OpenAI
from pydantic import BaseModel

EMBEDDING_MODEL = "openai/text-embedding-3-small"
EMBEDDING_COST_PER_1M_USD = 0.02
MAX_EMBED_BATCH_SIZE = 64

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingError(Exception):
    """Raised when embedding generation fails."""


class EmbeddingBatchResult(BaseModel):
    """Batch of dense float vectors plus token and cost telemetry."""

    vectors: list[list[float]]
    model: str
    prompt_tokens: int = 0
    cost_usd: float = 0.0


class EmbedderProtocol(Protocol):
    """Protocol implemented by both OpenRouter and offline mock embedders."""

    model_name: str

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult: ...


def pack_vector(vec: list[float]) -> bytes:
    """Pack a float vector into compact little-endian float32 bytes."""
    return struct.pack(f"<{len(vec)}f", *vec)


def unpack_vector(blob: bytes) -> list[float]:
    """Unpack little-endian float32 bytes back into a list of floats."""
    if not blob:
        return []
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob))


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    denom = math.sqrt(norm_a) * math.sqrt(norm_b)
    if denom == 0.0:
        return 0.0
    return dot / denom


class OpenRouterEmbedder:
    """Batched OpenRouter embeddings client using the OpenAI SDK."""

    def __init__(
        self,
        api_key: str,
        model_name: str = EMBEDDING_MODEL,
        client: Any | None = None,
    ) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise EmbeddingError(
                    "OPENROUTER_API_KEY is not configured for live embeddings."
                )
            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=self.api_key,
            )
        return self._client

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        if not texts:
            return EmbeddingBatchResult(vectors=[], model=self.model_name)

        client = self._get_client()
        all_vectors: list[list[float]] = []
        total_tokens = 0
        total_cost = 0.0

        for start in range(0, len(texts), MAX_EMBED_BATCH_SIZE):
            batch = texts[start : start + MAX_EMBED_BATCH_SIZE]
            try:
                resp = client.embeddings.create(model=self.model_name, input=batch)
            except Exception as exc:
                raise EmbeddingError(
                    f"OpenRouter embeddings failed: {type(exc).__name__}: {exc}"
                ) from exc

            ordered = sorted(resp.data, key=lambda d: getattr(d, "index", 0))
            for item in ordered:
                all_vectors.append([float(v) for v in item.embedding])

            usage = getattr(resp, "usage", None)
            if usage is not None:
                pt = int(getattr(usage, "prompt_tokens", 0) or 0)
                total_tokens += pt
                reported_cost = getattr(usage, "cost", None)
                if reported_cost is None:
                    extra = getattr(usage, "model_extra", None) or {}
                    if isinstance(extra, dict):
                        reported_cost = extra.get("cost")
                if reported_cost is not None:
                    total_cost += float(reported_cost)
                else:
                    total_cost += (pt / 1_000_000.0) * EMBEDDING_COST_PER_1M_USD

        return EmbeddingBatchResult(
            vectors=all_vectors,
            model=self.model_name,
            prompt_tokens=total_tokens,
            cost_usd=total_cost,
        )


class MockEmbedder:
    """Deterministic zero-cost hash-projection embedder for offline tests and demos."""

    def __init__(self, dim: int = 128) -> None:
        self.dim = dim
        self.model_name = "mock-hash-128"

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            return vec
        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        return EmbeddingBatchResult(
            vectors=[self._embed_one(t) for t in texts],
            model=self.model_name,
            prompt_tokens=0,
            cost_usd=0.0,
        )
