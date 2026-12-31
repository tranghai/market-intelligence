"""Qdrant as the vector index: hybrid search, dense and sparse vectors merged with RRF.
The collection and its payload indexes are created by infra/qdrant_init.py."""
from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient, models

from mi.shared.application.ports.embedding import Vectors
from mi.shared.application.ports.vector_index import IndexPoint, ScoredChunk

MIN_PREFETCH = 20
SCROLL_PAGE = 1000
BOTH = ("dense", "sparse")            # by meaning and by words


class QdrantIndex:
    def __init__(self, client: QdrantClient, collection: str, search_by: tuple[str, ...] = BOTH):
        """search_by: one of the two alone, only to compare them."""
        self._client = client
        self._collection = collection
        self._search_by = search_by

    @classmethod
    def at(cls, url: str, collection: str, search_by: tuple[str, ...] = BOTH) -> QdrantIndex:
        return cls(QdrantClient(url=url), collection, search_by)

    def upsert(self, points: list[IndexPoint]) -> None:
        self._client.upsert(collection_name=self._collection, points=[
            models.PointStruct(id=p.chunk_id, payload=p.payload,
                               vector={"dense": p.vectors.dense, "sparse": _sparse(p.vectors)}) for p in points])

    def delete(self, chunk_ids: list[str]) -> None:
        self._client.delete(collection_name=self._collection, points_selector=models.PointIdsList(points=chunk_ids))

    def set_payload(self, version_id: str, payload: dict[str, Any]) -> None:
        self._client.set_payload(collection_name=self._collection, payload=payload,
                                 points=models.Filter(must=[_equals("version_id", version_id)]))

    def licences(self) -> dict[str, str]:
        found: dict[str, str] = {}
        page = None
        while True:
            points, page = self._client.scroll(self._collection, limit=SCROLL_PAGE, offset=page,
                                               with_payload=["license_status"])
            found |= {str(p.id): (p.payload or {}).get("license_status", "") for p in points}
            if page is None:
                return found

    def search(self, vectors: Vectors, k: int, *, dataset: str | None = None, tenant: str | None = None,
               document_ids: list[str] | None = None) -> list[ScoredChunk]:
        must = [_equals("license_status", "APPROVED"),
                _any_of("tenant_scope", ["shared"] + ([tenant] if tenant else []))]
        if dataset:
            must.append(_equals("dataset_code", dataset))
        if document_ids is not None:
            must.append(_any_of("document_id", document_ids))
        allowed = models.Filter(must=must, must_not=[_equals("injection_risk", "high")])
        limit = max(MIN_PREFETCH, k * 4)
        queries = {"dense": vectors.dense, "sparse": _sparse(vectors)}
        found = self._client.query_points(
            collection_name=self._collection,
            prefetch=[models.Prefetch(query=queries[name], using=name, filter=allowed, limit=limit)
                      for name in self._search_by],
            query=models.FusionQuery(fusion=models.Fusion.RRF), limit=k, with_payload=False).points
        return [ScoredChunk(str(p.id), float(p.score)) for p in found]


def _sparse(vectors: Vectors) -> models.SparseVector:
    return models.SparseVector(indices=vectors.sparse_indices, values=vectors.sparse_values)


def _equals(key: str, value: str) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _any_of(key: str, values: list[str]) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchAny(any=values))
