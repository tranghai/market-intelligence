"""What an ingestion run reads and writes in the database."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Protocol

from mi.data_pipeline.domain.ingestion import DatasetConfig, RawRecord, RunSummary
from mi.data_pipeline.domain.observations import IndicatorPoint, LoadResult, TradePoint
from mi.data_pipeline.domain.quality import CheckResult, QualityRule
from mi.shared.domain.documents import ChunkPiece, DocumentItem


class RunLog(Protocol):
    """Catalog lookups, runs, raw files, checks and checkpoints."""

    def dataset(self, dataset_code: str) -> DatasetConfig: ...

    def can_fetch(self, dataset_id: Any) -> bool:
        """The database's answer: approved, and its rights review is current."""
        ...

    def approved_api_datasets(self) -> list[str]: ...

    def start(self, dataset_id: Any, job_type: str, connector_version: str, code_version: str | None) -> Any: ...

    def finish(self, run_id: Any, summary: RunSummary, state: str, error_code: str | None = None,
               detail: str | None = None) -> None: ...

    def cursor(self, dataset_id: Any) -> dict[str, Any] | None: ...

    def save_cursor(self, dataset_id: Any, run_id: Any, cursor: dict[str, Any]) -> None: ...

    def requests_today(self, dataset_id: Any) -> int: ...

    def find_asset(self, dataset_id: Any, sha256: str) -> Any | None: ...

    def add_asset(self, dataset_id: Any, run_id: Any, object_key: str, record: RawRecord) -> Any: ...

    def learn_asset_address(self, asset_id: Any, url: str) -> None:
        """Fill in the address of a file that was first loaded without one."""
        ...

    def log_fetch(self, run_id: Any, outcome: str, *, asset_id: Any = None, url: str | None = None,
                  http_status: int | None = None) -> None: ...

    def save_checks(self, run_id: Any, checks: list[CheckResult]) -> None: ...

    def save_skipped(self, run_id: Any, skipped: list[dict[str, Any]]) -> None: ...


class ObservationStore(Protocol):
    """Numbers with their releases, revisions and evidence. items: (point, raw asset id, release date)."""

    def load_indicators(self, dataset_id: Any, run_id: Any,
                        items: list[tuple[IndicatorPoint, Any, date]], *, whole_list: bool) -> LoadResult:
        """whole_list: items are all the dataset has, so what is missing is withdrawn and a correction of a sentence,
        note, date or page counts as a change."""
        ...

    def load_trades(self, dataset_id: Any, run_id: Any, items: list[tuple[TradePoint, Any, date]]) -> LoadResult: ...

    def retire_preliminary_trade(self, dataset_code: str, *, partner: str, commodity: str, flow: str,
                                 period_start: date, frequency: str, dimensions: str) -> None:
        """A preliminary row that the official table no longer has stops being the latest value."""
        ...


class QualityFigures(Protocol):
    """Counts over the rows a run touched. kind: 'indicator' or 'trade'."""

    def rules(self, dataset_id: Any) -> list[QualityRule]: ...

    def negative_values(self, dataset_id: Any, run_id: Any, kind: str, except_units: list[str]) -> int: ...

    def without_unit(self, dataset_id: Any, run_id: Any) -> int: ...

    def reversed_periods(self, dataset_id: Any, run_id: Any, kind: str) -> int: ...

    def without_provenance(self, dataset_id: Any, run_id: Any, kind: str) -> int: ...

    def several_latest(self, dataset_id: Any, kind: str) -> int: ...

    def outside_country(self, dataset_id: Any, run_id: Any, geo: str) -> int: ...

    def groups_over_total(self, dataset_id: Any, run_id: Any,
                          tolerance: float) -> tuple[int, int, list[dict[str, Any]]]:
        """(blocks compared, blocks whose groups add up to more than their total, those blocks)."""
        ...


class DocumentStore(Protocol):
    """Documents, versions, chunks, their evidence and the jobs for the vector index."""

    def find(self, dataset_id: Any, canonical_url: str) -> Any | None: ...

    def find_same_file(self, dataset_id: Any, asset_id: Any, canonical_url: str) -> Any | None:
        """The document already holding this exact file, when one of the two addresses is only a file name."""
        ...

    def add(self, dataset_id: Any, doc: DocumentItem) -> Any: ...

    def update(self, document_id: Any, doc: DocumentItem) -> None: ...

    def set_address(self, document_id: Any, canonical_url: str) -> None: ...

    def current_version(self, document_id: Any) -> tuple[Any, int, str, str | None] | None:
        """(version id, version number, text sha256, parser)."""
        ...

    def retire_version(self, version_id: Any) -> list[Any]:
        """Turn is_current off; returns the version's chunk ids."""
        ...

    def add_version(self, document_id: Any, version_no: int, asset_id: Any, retention: str,
                    doc: DocumentItem) -> Any: ...

    def asset_origin(self, asset_id: Any) -> tuple[datetime, str | None]:
        """(fetched at, address) of the raw file."""
        ...

    def add_chunk(self, version_id: Any, chunk_no: int, piece: ChunkPiece, kept_text: str | None, sha256: str,
                  embedding_model: str) -> Any: ...

    def add_chunk_evidence(self, chunk_id: Any, dataset_id: Any, asset_id: Any, *, locator: dict[str, Any],
                           quote: str | None, source_url: str | None, published_at: datetime | None,
                           retrieved_at: datetime, sha256: str) -> None: ...

    def queue_index_job(self, op: str, version_id: Any, chunk_ids: list[Any]) -> None:
        """op: 'upsert' or 'delete'."""
        ...


class IngestUnitOfWork(Protocol):
    """The stores on one connection; nothing is kept until commit."""
    runs: RunLog
    observations: ObservationStore
    quality: QualityFigures
    documents: DocumentStore

    def commit(self) -> None: ...

    def rollback(self) -> None: ...
