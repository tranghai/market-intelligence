"""doc.* and the evidence of chunks. Row triggers keep the text within the dataset's retention."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import Connection

from mi.shared.domain.documents import ChunkPiece, DocumentItem

COLLECTION = "mi_chunks_v1"           # recorded with each chunk; created by infra/qdrant_init.py


class PostgresDocuments:
    def __init__(self, conn: Connection):
        self._conn = conn

    def find(self, dataset_id: UUID, canonical_url: str) -> UUID | None:
        row = self._conn.execute("SELECT document_id FROM doc.documents WHERE dataset_id = %s AND canonical_url = %s",
                                 (dataset_id, canonical_url)).fetchone()
        return row[0] if row else None

    def find_same_file(self, dataset_id: UUID, asset_id: UUID, canonical_url: str) -> UUID | None:
        row = self._conn.execute(
            """SELECT d.document_id FROM doc.documents d
               JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current
               WHERE d.dataset_id = %s AND v.raw_asset_id = %s
                 AND (d.canonical_url LIKE 'file:%%' OR %s LIKE 'file:%%')
               ORDER BY d.canonical_url LIKE 'file:%%', d.document_id LIMIT 1""",
            (dataset_id, asset_id, canonical_url)).fetchone()
        return row[0] if row else None

    def add(self, dataset_id: UUID, doc: DocumentItem) -> UUID:
        return self._conn.execute(
            """INSERT INTO doc.documents (dataset_id, canonical_url, title, doc_type, publisher, language,
                                          published_at, sector_codes, doc_number)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING document_id""",
            (dataset_id, doc.canonical_url, doc.title, doc.doc_type, doc.publisher, doc.language,
             doc.published_at, doc.sector_codes, doc.doc_number)).fetchone()[0]

    def update(self, document_id: UUID, doc: DocumentItem) -> None:
        self._conn.execute(
            """UPDATE doc.documents SET title = COALESCE(%s, title), publisher = COALESCE(%s, publisher),
                      published_at = COALESCE(%s, published_at), doc_number = COALESCE(%s, doc_number)
               WHERE document_id = %s""", (doc.title, doc.publisher, doc.published_at, doc.doc_number, document_id))

    def set_address(self, document_id: UUID, canonical_url: str) -> None:
        self._conn.execute("UPDATE doc.documents SET canonical_url = %s WHERE document_id = %s AND canonical_url <> %s",
                           (canonical_url, document_id, canonical_url))

    def current_version(self, document_id: UUID) -> tuple[UUID, int, str, str | None] | None:
        return self._conn.execute(
            """SELECT version_id, version_no, text_sha256, parser FROM doc.document_versions
               WHERE document_id = %s AND is_current""", (document_id,)).fetchone()

    def retire_version(self, version_id: UUID) -> list[UUID]:
        self._conn.execute("UPDATE doc.document_versions SET is_current = false WHERE version_id = %s", (version_id,))
        return [r[0] for r in self._conn.execute("SELECT chunk_id FROM doc.document_chunks WHERE version_id = %s",
                                                 (version_id,)).fetchall()]

    def add_version(self, document_id: UUID, version_no: int, asset_id: UUID, retention: str,
                    doc: DocumentItem) -> UUID:
        return self._conn.execute(
            """INSERT INTO doc.document_versions (document_id, version_no, raw_asset_id, content_retention,
                                                  text_sha256, parser, injection_risk, page_count, is_current)
               VALUES (%s, %s, %s, %s::catalog.content_retention, %s, %s, %s::doc.injection_risk, %s, true)
               RETURNING version_id""",
            (document_id, version_no, asset_id, retention, doc.text_sha256, doc.parser, doc.injection_risk,
             doc.page_count)).fetchone()[0]

    def asset_origin(self, asset_id: UUID) -> tuple[datetime, str | None]:
        return self._conn.execute("SELECT fetched_at, source_url FROM ingest.raw_assets WHERE raw_asset_id = %s",
                                  (asset_id,)).fetchone()

    def add_chunk(self, version_id: UUID, chunk_no: int, piece: ChunkPiece, kept_text: str | None, sha256: str,
                  embedding_model: str) -> UUID:
        return self._conn.execute(
            """INSERT INTO doc.document_chunks (version_id, chunk_no, text, text_sha256, token_count, page_from,
                                                page_to, section_path, char_start, char_end, embedding_model,
                                                qdrant_collection)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING chunk_id""",
            (version_id, chunk_no, kept_text, sha256, len((piece.text or "").split()), piece.page_from,
             piece.page_to, piece.section_path, piece.char_start, piece.char_end, embedding_model,
             COLLECTION)).fetchone()[0]

    def add_chunk_evidence(self, chunk_id: UUID, dataset_id: UUID, asset_id: UUID, *, locator: dict[str, Any],
                           quote: str | None, source_url: str | None, published_at: datetime | None,
                           retrieved_at: datetime, sha256: str) -> None:
        self._conn.execute(
            """INSERT INTO evidence.evidence_items (kind, target_id, raw_asset_id, dataset_id, locator, quote_excerpt,
                                                    source_url, source_published_at, retrieved_at, content_hash)
               VALUES ('chunk', %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (kind, target_id, content_hash) DO NOTHING""",
            (chunk_id, asset_id, dataset_id, json.dumps(locator, ensure_ascii=False), quote, source_url,
             published_at, retrieved_at, sha256))

    def queue_index_job(self, op: str, version_id: UUID, chunk_ids: list[UUID]) -> None:
        self._conn.execute(
            "INSERT INTO ops.index_outbox (op, version_id, chunk_ids, reason) VALUES (%s, %s, %s, 'new_version')",
            (op, version_id, chunk_ids))
