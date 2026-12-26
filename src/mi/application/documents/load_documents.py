"""Store parsed documents with versions, chunk evidence and index jobs.

  * A document is (dataset, address); its current version is the one is_current.
  * The same text again adds nothing, unless an older chunker split it: then it is a new version with new chunks.
  * A file loaded without its address ("file:name") and given again with one keeps its document: the address is
    filled in, and no second copy is made.
  * New text adds version_no + 1, retires the old version and queues its chunks for deletion from the index.
  * Every new chunk gets evidence with its pages, section and character span, and a quote if quoting is allowed.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

from mi.application.ports.ingestion import DocumentStore
from mi.domain.access import quote_to_keep, text_to_keep
from mi.domain.documents import DocumentItem, DocumentLoadResult, is_file_address, same_version, sha256_of
from mi.domain.ingestion import DatasetConfig


def load_documents(store: DocumentStore, dataset: DatasetConfig, items: list[tuple[DocumentItem, Any, date]],
                   embedding_model: str) -> DocumentLoadResult:
    """items: (document, raw asset id, release date). Runs inside the caller's transaction."""
    result = DocumentLoadResult()
    for doc, asset_id, release_date in items:
        document_id = _find_or_add(store, dataset, doc, asset_id, result)
        current = store.current_version(document_id)
        version_no = 1
        if current:
            old_version, old_no, old_sha256, old_parser = current
            if same_version(old_sha256, old_parser, doc):
                result.unchanged += 1
                continue
            version_no = old_no + 1
            old_chunks = store.retire_version(old_version)
            if old_chunks:
                store.queue_index_job("delete", old_version, old_chunks)
        version_id = store.add_version(document_id, version_no, asset_id, dataset.retention, doc)
        result.new_versions += 1
        chunk_ids = _add_chunks(store, dataset, doc, version_id, asset_id, release_date, embedding_model)
        result.chunks += len(chunk_ids)
        if chunk_ids and dataset.rights.may_embed and doc.injection_risk != "high":
            store.queue_index_job("upsert", version_id, chunk_ids)
    return result


def _find_or_add(store: DocumentStore, dataset: DatasetConfig, doc: DocumentItem, asset_id: Any,
                 result: DocumentLoadResult) -> Any:
    document_id = (store.find(dataset.dataset_id, doc.canonical_url)
                   or store.find_same_file(dataset.dataset_id, asset_id, doc.canonical_url))
    if document_id is None:
        result.new_documents += 1
        return store.add(dataset.dataset_id, doc)
    if not is_file_address(doc.canonical_url):
        store.set_address(document_id, doc.canonical_url)
    store.update(document_id, doc)
    return document_id


def _add_chunks(store: DocumentStore, dataset: DatasetConfig, doc: DocumentItem, version_id: Any, asset_id: Any,
                release_date: date, embedding_model: str) -> list[Any]:
    fetched_at, file_url = store.asset_origin(asset_id)
    source_url = file_url if is_file_address(doc.canonical_url) else doc.canonical_url
    published_at = doc.published_at or datetime.combine(release_date, time(), UTC)
    limit = dataset.rights.excerpt_max_chars
    chunk_ids = []
    for no, piece in enumerate(doc.chunks):
        kept = text_to_keep(piece.text, dataset.retention, limit)
        digest = sha256_of(piece.text or "")
        chunk_id = store.add_chunk(version_id, no, piece, kept, digest, embedding_model)
        store.add_chunk_evidence(
            chunk_id, dataset.dataset_id, asset_id,
            locator={"chunk_no": no, "page_from": piece.page_from, "page_to": piece.page_to,
                     "section_path": piece.section_path, "chars": [piece.char_start, piece.char_end]},
            quote=quote_to_keep(kept, dataset.rights.may_quote, limit), source_url=source_url,
            published_at=published_at, retrieved_at=fetched_at, sha256=digest)
        chunk_ids.append(chunk_id)
    return chunk_ids
