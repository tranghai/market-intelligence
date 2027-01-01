"""What agents may read. Every method returns only datasets that may be used now (catalog.can_fetch),
as plain values ready for JSON."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

Row = dict[str, Any]


@dataclass(frozen=True)
class PeriodFilter:
    """Filters that trade flows and indicators share. dimensions: {} plain values only, "any" every
    breakdown, an object keeps the rows containing it."""
    period_from: str | None
    period_to: str | None
    frequency: str | None
    dataset: str | None
    dimensions: Any
    limit: int


@dataclass(frozen=True)
class TradeQuery:
    reporter: str
    flow: str
    partners: list[str]               # empty: all
    commodities: list[str]            # empty: all
    period: PeriodFilter


@dataclass(frozen=True)
class IndicatorQuery:
    indicator: str                    # our code, or an external one such as a World Bank series
    geo: str
    period: PeriodFilter


class MetricReader(Protocol):
    def datasets(self, topic: str | None) -> list[Row]: ...

    def trade(self, query: TradeQuery) -> list[Row]: ...

    def indicator(self, query: IndicatorQuery) -> list[Row]: ...

    def indicators(self, sectors: list[str]) -> list[Row]:
        """Those of the sectors that have figures now. A published growth is not listed alone: growth names it."""
        ...


class NameReader(Protocol):
    def names(self) -> dict[str, list[Row]]:
        """kind, code and Vietnamese name of every commodity group ("commodity") and country ("partner")."""
        ...


class PassageReader(Protocol):
    def chunks(self, chunk_ids: list[str], as_of: str) -> dict[str, Row]:
        """Current, not risky chunks by id, with rights, evidence id and legal status on as_of."""
        ...

    def rule_chunks(self, document_ids: list[str], hs_code: str) -> list[str]:
        """Current chunks with the row of a table of product rules for the code or its chapter, the closest first."""
        ...

    def documents_of_agreement(self, agreement: str) -> list[str]: ...

    def documents_numbered(self, doc_number: str) -> list[str]: ...

    def loaded_numbers(self, doc_numbers: list[str]) -> set[str]: ...

    def amendments(self, doc_number: str, as_of: str) -> list[tuple[str, str, str]]:
        """(from_doc, relation, to_doc) of texts amending or correcting this one, or the other way round,
        in effect on as_of."""
        ...

    def legal_status(self, doc_number: str, as_of: str) -> str: ...


class EvidenceReader(Protocol):
    def evidence(self, evidence_id: str) -> Row | None: ...

    def target(self, kind: str, target_id: str) -> Row:
        """The number or passage the evidence supports."""
        ...


@dataclass(frozen=True)
class WebPage:
    url: str
    title: str
    text: str                         # passages of the page, as the search engine returned them


@dataclass(frozen=True)
class WebPolicy:
    domains: tuple[str, ...]
    daily_quota: int
    used_today: int
    max_chars: int                    # of a page that may be read


class Reranker(Protocol):
    def scores(self, question: str, passages: Sequence[str]) -> list[float]:
        """How well each passage answers the question; higher is better."""
        ...


class WebSearcher(Protocol):
    def search(self, query: str, domains: list[str], limit: int) -> list[WebPage]:
        """Raises WebSearchRefused when the search engine does not answer."""
        ...

    def read(self, url: str, query: str) -> WebPage | None:
        """The passages of one page that are about the query, from further down the page than a search goes. None: the
        page cannot be read. Raises WebSearchRefused as search does."""
        ...


class WebEvidence(Protocol):
    def policy(self) -> WebPolicy | None:
        """None: the catalog does not allow web search now."""
        ...

    def record_search(self) -> None: ...

    def keep(self, page: WebPage, digest: str, retrieved_at: datetime) -> str:
        """Store address, title, time and digest, not the text. The same digest keeps the evidence id it has."""
        ...
