"""The index that finds chunks by meaning and by words. It holds no text: that stays in the database."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from mi.shared.application.ports.embedding import Vectors


@dataclass
class IndexPoint:
    chunk_id: str
    vectors: Vectors
    payload: dict[str, Any]


@dataclass
class ScoredChunk:
    chunk_id: str
    score: float


class VectorIndex(Protocol):
    def upsert(self, points: list[IndexPoint]) -> None: ...

    def delete(self, chunk_ids: list[str]) -> None: ...

    def set_payload(self, version_id: str, payload: dict[str, Any]) -> None: ...

    def licences(self) -> dict[str, str]:
        """The licence status of every stored chunk, by its id."""
        ...

    def search(self, vectors: Vectors, k: int, *, dataset: str | None = None, tenant: str | None = None,
               document_ids: list[str] | None = None) -> list[ScoredChunk]:
        """Best chunks first. Only approved, shared (or the tenant's) and not risky ones."""
        ...
