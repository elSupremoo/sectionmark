"""Stand-ins for the models, so that the default tests need no download and no network."""

from __future__ import annotations

import re
import zlib

import numpy as np


class HashEmbedder:
    """A bag of words hashed into a vector. Texts that share words come out similar."""

    name = "hash"
    size = 256

    def query(self, text: str) -> np.ndarray:
        vector = np.zeros(self.size, dtype=np.float32)
        for word in re.findall(r"[a-z0-9]{3,}", text.lower()):
            vector[zlib.crc32(word.encode()) % self.size] += 1.0
        return vector / (np.linalg.norm(vector) or 1.0)

    def passages(self, texts) -> np.ndarray:
        return np.array([self.query(t) for t in texts])


class OverlapReranker:
    name = "overlap"

    def score(self, query, texts):
        words = set(re.findall(r"[a-z]{4,}", query.lower()))
        return [float(len(words & set(re.findall(r"[a-z]{4,}", t.lower())))) for t in texts]
