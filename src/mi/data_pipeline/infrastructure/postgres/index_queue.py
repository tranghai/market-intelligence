"""ops.index_outbox, the jobs for the vector index."""
from __future__ import annotations

from uuid import UUID

from psycopg import Connection

from mi.data_pipeline.application.ports.documents import ChunkForIndex, IndexJob


class PostgresIndexQueue:
    def __init__(self, conn: Connection):
        self._conn = conn

    def count_pending(self) -> int:
        n = self._conn.execute("SELECT count(*) FROM ops.index_outbox WHERE processed_at IS NULL").fetchone()[0]
        self._conn.commit()
        return n

    def pending(self, limit: int | None) -> list[IndexJob]:
        rows = self._conn.execute(
            """SELECT outbox_id, op, version_id, chunk_ids, payload_patch FROM ops.index_outbox
               WHERE processed_at IS NULL ORDER BY outbox_id LIMIT %s""", (limit,)).fetchall()
        self._conn.commit()
        return [IndexJob(*r) for r in rows]

    def chunks(self, chunk_ids: list[UUID]) -> list[ChunkForIndex]:
        return [ChunkForIndex(*r) for r in self._conn.execute("""
            SELECT c.chunk_id, c.text, c.page_from, c.page_to, c.section_path, c.chunk_no,
                   v.version_id, v.content_retention::text, v.injection_risk::text,
                   d.document_id, d.title, d.doc_type, d.language, d.canonical_url, d.published_at, d.sector_codes,
                   d.tenant_id, s.dataset_code, s.license_status::text, src.source_code, COALESCE(r.may_embed, false)
            FROM doc.document_chunks c
            JOIN doc.document_versions v USING (version_id)
            JOIN doc.documents d USING (document_id)
            JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id
            JOIN catalog.data_sources src ON src.source_id = s.source_id
            LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
            WHERE c.chunk_id = ANY(%s) ORDER BY c.chunk_no""", (chunk_ids,)).fetchall()]

    def mark_indexed(self, chunk_ids: list[UUID], model: str) -> None:
        self._conn.execute("UPDATE doc.document_chunks SET indexed_at = now(), embedding_model = %s "
                           "WHERE chunk_id = ANY(%s)", (model, chunk_ids))

    def done(self, outbox_id: int, note: str | None) -> None:
        self._conn.execute("UPDATE ops.index_outbox SET processed_at = now(), attempts = attempts + 1, last_error = %s "
                           "WHERE outbox_id = %s", (note, outbox_id))
        self._conn.commit()

    def failed(self, outbox_id: int, error: str) -> None:
        self._conn.rollback()
        self._conn.execute("UPDATE ops.index_outbox SET attempts = attempts + 1, last_error = %s WHERE outbox_id = %s",
                           (error, outbox_id))
        self._conn.commit()
