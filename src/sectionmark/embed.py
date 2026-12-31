"""The two small models search uses. Both run on the CPU through ONNX Runtime."""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from typing import Protocol

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


class Embedder(Protocol):
    name: str

    def passages(self, texts: Iterable[str]) -> np.ndarray: ...

    def query(self, text: str) -> np.ndarray: ...


class Reranker(Protocol):
    name: str

    def score(self, query: str, texts: Sequence[str]) -> list[float]: ...


class FastEmbedder:
    # bge models are trained with this line in front of questions, not in front of passages.
    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, name: str, cache_dir: str):
        from fastembed import TextEmbedding

        self.name = name
        self.prefix = self.QUERY_PREFIX if "bge" in name.lower() else ""
        self.model = TextEmbedding(name, cache_dir=cache_dir)

    def passages(self, texts):
        return np.array(list(self.model.embed(texts, batch_size=32)), dtype=np.float32)

    def query(self, text):
        return next(iter(self.model.embed([self.prefix + text])))


class FastReranker:
    """A cross-encoder: it reads question and passage together, so it is slower and better."""

    def __init__(self, name: str, cache_dir: str):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = name
        self.model = TextCrossEncoder(name, cache_dir=cache_dir)

    def score(self, query, texts):
        return [float(s) for s in self.model.rerank(query, list(texts), batch_size=16)]
