"""A tiny bag-of-words stand-in for tests and dry runs, never for real retrieval."""
from __future__ import annotations

import hashlib
import math
import re

from mi.shared.application.ports.embedding import Vectors

DENSE_SIZE = 1024


class HashEmbedder:
    name = "hash-test"

    def embed(self, texts: list[str]) -> list[Vectors]:
        return [self._vectors(t) for t in texts]

    @staticmethod
    def _vectors(text: str) -> Vectors:
        counts: dict[int, float] = {}
        for token in re.findall(r"\w+", text.lower()):
            h = int.from_bytes(hashlib.sha1(token.encode(), usedforsecurity=False).digest()[:4], "big")
            counts[h] = counts.get(h, 0.0) + 1.0
        dense = [0.0] * DENSE_SIZE
        for h, c in counts.items():
            dense[h % DENSE_SIZE] += c
        norm = math.sqrt(sum(v * v for v in dense)) or 1.0
        indices = sorted(counts)
        return Vectors([v / norm for v in dense], indices, [counts[i] for i in indices])
