"""Embedding providers. Production stays fail-closed unless explicitly configured."""

from __future__ import annotations

import hashlib
import math
import os
from typing import Protocol

import httpx

from app.model.draft_changes import GovernanceProblem

FIXTURE_MODEL = "sample-fixture-embedder"
FIXTURE_DIM = 32


class Embedder(Protocol):
    model_name: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]:
        ...


class UnavailableEmbedder:
    model_name = "unavailable"
    dimensions = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise GovernanceProblem("dependency_unavailable", "Embedding 网关尚未配置")


class FixtureEmbedder:
    """Deterministic sample vectors for isolated tests. Not a live embedding model."""

    model_name = FIXTURE_MODEL
    dimensions = FIXTURE_DIM

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_fixture_vector(text) for text in texts]


class GatewayEmbedder:
    def __init__(self, base_url: str, api_key: str, model_name: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.dimensions = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            response = httpx.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model_name, "input": texts},
                timeout=20.0,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            raise GovernanceProblem("dependency_unavailable", "Embedding 网关超时或返回异常") from exc
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise GovernanceProblem("dependency_unavailable", "Embedding 返回条数与输入不一致")
        ordered = sorted(rows, key=lambda item: int(item.get("index", 0)))
        vectors = []
        for item in ordered:
            vector = item.get("embedding")
            if not isinstance(vector, list) or not vector:
                raise GovernanceProblem("dependency_unavailable", "Embedding 返回向量异常")
            vectors.append([float(value) for value in vector])
        dims = {len(item) for item in vectors}
        if len(dims) != 1:
            raise GovernanceProblem("dependency_unavailable", "Embedding 返回维度不一致")
        self.dimensions = dims.pop()
        return vectors


def embedder_from_env() -> Embedder:
    # Tests and production stay fail-closed unless embedding is explicitly configured.
    # Do not read project .env from this module.
    base = os.environ.get("ONTOCORE_EMBEDDING_BASE_URL") or ""
    key = os.environ.get("ONTOCORE_EMBEDDING_API_KEY") or ""
    model = os.environ.get("ONTOCORE_EMBEDDING_MODEL") or ""
    if base and key and model:
        return GatewayEmbedder(base, key, model)
    return UnavailableEmbedder()


def _fixture_vector(text: str) -> list[float]:
    vec = [0.0] * FIXTURE_DIM
    lowered = (text or "").lower()
    for index in range(max(len(lowered) - 1, 0)):
        gram = lowered[index:index + 2]
        digest = int(hashlib.sha256(gram.encode()).hexdigest(), 16)
        vec[digest % FIXTURE_DIM] += 1.0
    norm = math.sqrt(sum(value * value for value in vec)) or 1.0
    return [value / norm for value in vec]


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True))
