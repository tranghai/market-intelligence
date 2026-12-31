"""doc.*: the current version of every document, with the chunks that belong in the vector index."""
from __future__ import annotations

from psycopg import Connection

from mi.data_pipeline.application.ports.documents import LoadedText

_CURRENT = """
SELECT COALESCE(d.title, d.canonical_url, d.document_id::text), s.dataset_code, d.doc_number, a.sha256,
       COALESCE(array_agg(c.chunk_id::text ORDER BY c.chunk_no)
                FILTER (WHERE c.text IS NOT NULL AND r.may_embed AND v.injection_risk <> 'high'), '{}'),
       COALESCE(v.page_count, 0) - (SELECT count(DISTINCT page) FROM doc.document_chunks x,
                                    generate_series(x.page_from, x.page_to) AS page WHERE x.version_id = v.version_id)
FROM doc.documents d
JOIN catalog.source_datasets s USING (dataset_id)
LEFT JOIN catalog.dataset_rights r USING (dataset_id)
JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current
JOIN ingest.raw_assets a ON a.raw_asset_id = v.raw_asset_id
LEFT JOIN doc.document_chunks c ON c.version_id = v.version_id
GROUP BY d.document_id, s.dataset_code, a.sha256, v.version_id
ORDER BY s.dataset_code, d.title"""


class PostgresLoadedTexts:
    def __init__(self, conn: Connection):
        self._conn = conn

    def current(self) -> list[LoadedText]:
        return [LoadedText(*row) for row in self._conn.execute(_CURRENT).fetchall()]
