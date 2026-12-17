"""Embedding backends that need no API key.

- LocalMiniLMEmbeddings: Chroma's bundled all-MiniLM-L6-v2 ONNX model (downloaded once
  to ~/.cache/chroma, ~80MB). Good semantic quality, runs on CPU.
- HashingEmbeddings: pure-Python hashed bag of words. No download at all; use it when
  you are offline. Lower quality, but deterministic.
"""

from __future__ import annotations

import hashlib
import math
import re

from langchain_core.embeddings import Embeddings


class LocalMiniLMEmbeddings(Embeddings):
    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._fn = DefaultEmbeddingFunction()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._fn(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class HashingEmbeddings(Embeddings):
    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        words = re.findall(r"[a-z0-9]+", text.lower())
        grams = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        for g in grams:
            h = int(hashlib.md5(g.encode()).hexdigest(), 16)
            vec[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def get_embeddings(kind: str) -> Embeddings:
    if kind == "local":
        return LocalMiniLMEmbeddings()
    if kind == "hash":
        return HashingEmbeddings()
    raise ValueError(f"Unknown embeddings backend {kind!r} (use 'local' or 'hash')")
