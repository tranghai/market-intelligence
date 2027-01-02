"""One ingestion run: what a source gets to work with and what it hands back."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from mi.data_pipeline.domain.access import AccessPolicy, Retention, Rights
from mi.data_pipeline.domain.observations import IndicatorPoint, TradePoint
from mi.shared.domain.documents import DocumentItem


@dataclass(frozen=True)
class DatasetConfig:
    """A dataset as the catalog describes it."""
    dataset_id: Any
    dataset_code: str
    source_code: str
    retention: Retention
    connector: str | None             # catalog.connector_configs.connector_class
    config: dict[str, Any]
    secret_ref: str | None            # a name like env:COMTRADE_API_KEY, never the secret
    policy: AccessPolicy | None
    rights: Rights


@dataclass(frozen=True)
class FetchContext:
    run_id: str
    dataset_code: str
    source_code: str
    cursor: dict[str, Any] | None     # watermark from ingest.run_checkpoints
    policy: AccessPolicy
    retention: Retention
    rights: Rights
    config: dict[str, Any] = field(default_factory=dict)   # catalog.connector_configs.config
    secret: str | None = field(default=None, repr=False)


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

    @property
    def release_date(self) -> date:
        """The publication date, or the day the file was fetched when the source gives none."""
        if self.release and self.release.release_date:
            return self.release.release_date
        return self.fetched_at.astimezone(UTC).date()


@dataclass
class ParsedBatch:
    indicators: list[IndicatorPoint] = field(default_factory=list)
    trades: list[TradePoint] = field(default_factory=list)
    documents: list[DocumentItem] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)   # rows the source could not read


@dataclass
class RunSummary:
    dataset_code: str
    run_id: str | None
    state: str                        # RUNNING, SUCCEEDED, PARTIAL_SUCCESS, QUARANTINED or FAILED
    records_fetched: int = 0
    raw_new: int = 0
    rows_new: int = 0
    rows_revised: int = 0
    rows_unchanged: int = 0
    rows_retired: int = 0
    rows_skipped: int = 0
    docs_new: int = 0                 # documents with a new version (new or changed text)
    docs_unchanged: int = 0
    chunks_new: int = 0
    error: str | None = None
    checks: list[dict[str, Any]] = field(default_factory=list)
    checks_not_implemented: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.state in ("SUCCEEDED", "PARTIAL_SUCCESS")


def raw_object_key(source_code: str, dataset_code: str, run_id: str, fetched_at: datetime, file_name: str) -> str:
    """Object key in the <prefix>-raw bucket: raw/{source}/{dataset}/{yyyy}/{mm}/{dd}/{run_id}/{file}"""
    safe = file_name.replace("/", "_").replace("\\", "_")
    return f"raw/{source_code}/{dataset_code}/{fetched_at:%Y/%m/%d}/{run_id}/{safe}"
