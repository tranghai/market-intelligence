"""Text to vectors."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class Vectors:
    dense: list[float]
    sparse_indices: list[int]
    sparse_values: list[float]


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[Vectors]: ...
