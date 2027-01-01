"""The tools of the Retrieval Gateway, the only way agents read data.

Every answer comes from datasets that may be used now, carries evidence ids so that every number or passage can
be cited, and respects the dataset's rights. The MCP server and the golden check both use this class."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mi.retrieval.application.codes import find_codes
from mi.retrieval.application.evidence import get_evidence
from mi.retrieval.application.metrics import query_metric
from mi.retrieval.application.passages import search_documents
from mi.retrieval.application.ports import (
    EvidenceReader,
    MetricReader,
    NameReader,
    PassageReader,
    Reranker,
    WebEvidence,
    WebSearcher,
)
from mi.retrieval.application.web import read_web_page, search_web
from mi.shared.application.ports.embedding import Embedder
from mi.shared.application.ports.vector_index import VectorIndex

SearchParts = tuple[VectorIndex, Embedder, Reranker | None]       # without a reranker the order of the index holds


@dataclass
class RetrievalTools:
    names: NameReader
    metrics: MetricReader
    passages: PassageReader
    evidence: EvidenceReader
    search_parts: Callable[[], SearchParts]       # called on the first search: the models are large
    web_evidence: WebEvidence
    web: WebSearcher | None = None                                # None: no key for a search engine
    tenant: str | None = None
    def list_datasets(self, topic: str | None = None) -> list[dict[str, Any]]:
        """Datasets an agent may use now, with what they cover and how they may be cited."""
        return self.metrics.datasets(topic)

    def find_codes(self, text: str) -> dict[str, list[dict[str, Any]]]:
        return find_codes(self.names, text)

    def find_indicators(self, sectors: list[str]) -> list[dict[str, Any]]:
        return self.metrics.indicators([s.upper() for s in sectors])

    def query_metric(self, metric: str = "trade", **filters: Any) -> dict[str, Any]:
        return query_metric(self.metrics, metric, **filters)

    def search_documents(self, query: str, k: int = 5, **filters: Any) -> list[dict[str, Any]]:
        index, embedder, reranker = self.search_parts()
        return search_documents(self.passages, self.names, index, embedder, query, k, tenant=self.tenant,
                                reranker=reranker, **filters)

    def get_evidence(self, evidence_id: str) -> dict[str, Any] | None:
        return get_evidence(self.evidence, evidence_id)

    def search_web(self, query: str) -> list[dict[str, Any]]:
        return search_web(self.web, self.web_evidence, query)

    def read_web_page(self, url: str, query: str) -> list[dict[str, Any]]:
        return read_web_page(self.web, self.web_evidence, url, query)
