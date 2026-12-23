"""Connector contract for the data foundation. Draft by Claude, 2026-12-17.

Keeps the DataConnector protocol from DATA_FOUNDATION_REQUIREMENTS and adds
what the review asked for: the access policy comes from the catalog (a
connector never picks its own rate limit), the dataset's retention level and
rights travel with every run, and a record can carry its release (vintage).

Nothing here downloads anything. The runner, not the connector, decides
whether a dataset may be fetched, by calling catalog.can_fetch().
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterator, Literal, Protocol

Retention = Literal["full_text", "excerpt_only", "metadata_only"]


@dataclass(frozen=True)
class AccessPolicy:
    """Row of catalog.access_policies."""
    allow_domains: tuple[str, ...]
    respect_robots: bool = True
    min_interval_s: float = 5.0
    user_agent: str = "MI-Research-Bot/0.1"
    daily_quota: int | None = None
    max_bytes: int = 50 * 1024 * 1024


@dataclass(frozen=True)
class Rights:
    """Row of catalog.dataset_rights (migration 0003)."""
    may_store_raw: bool
    may_transform: bool
    may_embed: bool
    may_quote: bool
    excerpt_max_chars: int
    cite_only: bool


@dataclass(frozen=True)
class FetchContext:
    run_id: str
    dataset_code: str
    source_code: str
    tenant_id: str | None            # None = shared data
    cursor: dict[str, Any] | None    # watermark from ingest.run_checkpoints
    policy: AccessPolicy
    retention: Retention
    rights: Rights
    config: dict[str, Any] = field(default_factory=dict)   # catalog.connector_configs.config


@dataclass
class Release:
    """What becomes a row of obs.dataset_releases."""
    release_date: date | None
    period_label: str | None          # e.g. "2026-11" or "2026-11-H1"
    is_preliminary: bool = False


@dataclass
class RawRecord:
    source_url: str
    fetched_at: datetime
    content_type: str
    payload: bytes
    file_name: str
    http_status: int | None = None
    etag: str | None = None
    last_modified: str | None = None
    release: Release | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.payload).hexdigest()


@dataclass(frozen=True)
class IndicatorPoint:
    """One value for obs.indicator_observations. The loader looks up the ids."""
    indicator: tuple[str, str]        # ("code", "MERCH_EXPORT_VALUE_WDI") or ("WB", "TX.VAL.MRCH.CD.WT")
    geo: tuple[str, str]              # (code_system, code), e.g. ("ISO3166", "VNM")
    period_start: date
    period_end: date
    frequency: str                    # 'Y', 'Q', 'M', 'H', 'D'
    value: Decimal | None
    reference_period: str             # becomes obs.dataset_releases.reference_period
    unit_code: str | None = None      # None = the indicator's default unit
    locator: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TradePoint:
    """One value for obs.trade_flows."""
    reporter: tuple[str, str]
    partner: tuple[str, str]
    flow_code: str                    # 'X', 'M', 'RX', 'RM'
    commodity: tuple[str, str]        # (system_code, code), e.g. ("HS2022", "0901")
    period_start: date
    period_end: date
    frequency: str                    # 'Y', 'M', 'H'
    value_usd: Decimal | None
    reference_period: str
    net_weight_kg: Decimal | None = None
    locator: dict[str, Any] = field(default_factory=dict)   # a "quote" here becomes evidence
    dimensions: dict[str, Any] = field(default_factory=dict)  # part of the grain, e.g. {"ytd_months": 11}
    is_preliminary: bool = False
    quantity: Decimal | None = None       # a quantity that is not a weight, such as a number of cars
    quantity_unit: str | None = None      # ref.units code, e.g. "COUNT"


@dataclass
class ChunkPiece:
    """One chunk of a document, as doc.document_chunks stores it."""
    text: str | None
    page_from: int | None = None
    page_to: int | None = None
    section_path: list[str] = field(default_factory=list)
    char_start: int | None = None
    char_end: int | None = None


@dataclass
class DocumentItem:
    """A document for doc.documents and its current version. A new text_sha256 makes a new version."""
    canonical_url: str
    title: str | None
    doc_type: str                       # legal_text, news, stat_report ... (doc.documents CHECK)
    chunks: list[ChunkPiece]
    text_sha256: str
    publisher: str | None = None
    language: str = "vi"
    published_at: datetime | None = None
    sector_codes: list[str] = field(default_factory=list)
    page_count: int | None = None
    parser: str | None = None
    injection_risk: str = "none"        # none, low, high
    doc_number: str | None = None       # legal texts: 14/2026/TT-BCT, ties to doc.legal_register


@dataclass
class ParsedBatch:
    indicators: list[IndicatorPoint] = field(default_factory=list)
    trades: list[TradePoint] = field(default_factory=list)
    documents: list[DocumentItem] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)   # rows the connector could not read


class DataConnector(Protocol):
    source_code: str

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        """List what is available (files, periods, series) without downloading bodies."""
        ...

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        """Yield raw records newer than ctx.cursor. All requests go through `http`
        (mi.ingest.http.PoliteFetcher), so the access policy applies."""
        ...

    def parse(self, record: RawRecord) -> ParsedBatch:
        """Turn one raw record into points. Must not touch the network or the database."""
        ...

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        """Watermark to store for the next run. Re-fetch the last 2 to 3 periods,
        because official sources revise them."""
        ...


def raw_object_key(source_code: str, dataset_code: str, run_id: str,
                   fetched_at: datetime, file_name: str) -> str:
    """Object key in the <prefix>-raw bucket:
    raw/{source}/{dataset}/{yyyy}/{mm}/{dd}/{run_id}/{file}"""
    safe = file_name.replace("/", "_").replace("\\", "_")
    return (f"raw/{source_code}/{dataset_code}/{fetched_at:%Y}/{fetched_at:%m}/{fetched_at:%d}/"
            f"{run_id}/{safe}")


def trim_for_retention(text: str, retention: Retention, rights: Rights) -> str | None:
    """Text that may be stored in doc.document_chunks for this dataset.
    The database enforces the same limits (doc.check_chunk_retention)."""
    if retention == "metadata_only":
        return None
    if retention == "excerpt_only":
        return text[: rights.excerpt_max_chars] if rights.may_quote else None
    return text


def can_fetch(conn: Any, dataset_code: str) -> bool:
    """Ask the database whether this dataset is approved and its rights review is current.
    `conn` is a psycopg connection as a role with EXECUTE on catalog.can_fetch."""
    row = conn.execute(
        "SELECT catalog.can_fetch(dataset_id) FROM catalog.source_datasets WHERE dataset_code = %s",
        (dataset_code,),
    ).fetchone()
    return bool(row and row[0])
