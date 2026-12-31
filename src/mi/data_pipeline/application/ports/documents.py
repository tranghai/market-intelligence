"""The queue of index jobs, the texts that are loaded, and the register of legal texts."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol


@dataclass
class IndexJob:
    """Row of ops.index_outbox."""
    outbox_id: int
    op: str                           # upsert, delete or update_payload
    version_id: Any
    chunk_ids: list[Any]
    payload_patch: dict[str, Any] | None


@dataclass
class ChunkForIndex:
    chunk_id: Any
    text: str | None
    page_from: int | None
    page_to: int | None
    section_path: list[str] | None
    chunk_no: int
    version_id: Any
    retention: str
    injection_risk: str
    document_id: Any
    title: str | None
    doc_type: str
    language: str
    canonical_url: str
    published_at: datetime | None
    sector_codes: list[str] | None
    tenant_id: Any
    dataset_code: str
    license_status: str
    source_code: str
    may_embed: bool


class IndexQueue(Protocol):
    def count_pending(self) -> int: ...

    def pending(self, limit: int | None) -> list[IndexJob]: ...

    def chunks(self, chunk_ids: list[Any]) -> list[ChunkForIndex]: ...

    def mark_indexed(self, chunk_ids: list[Any], model: str) -> None: ...

    def done(self, outbox_id: int, note: str | None) -> None:
        """Record the job as processed, and commit."""
        ...

    def failed(self, outbox_id: int, error: str) -> None:
        """Undo the job's changes and record the error; the next run tries it again."""
        ...


@dataclass(frozen=True)
class LoadedText:
    """The current version of a document."""
    title: str
    dataset_code: str
    doc_number: str | None
    sha256: str                       # of the original file or page
    chunk_ids: list[str]              # only those that may be indexed
    pages_without_text: int           # of a PDF: pages no chunk covers, such as a scan


@dataclass
class RegisterStatus:
    agreement: str | None
    doc_number: str
    status: str
    effective_from: date | None
    in_force_until: date | None
    repealed_by: str
    amended_by: str
    documents_loaded: int


class LegalRegister(Protocol):
    def save(self, text: dict[str, Any]) -> None: ...

    def replace_relations(self, doc_number: str, relations: list[dict[str, Any]]) -> None: ...

    def status(self, as_of: date) -> list[RegisterStatus]: ...

    def commit(self) -> None: ...
