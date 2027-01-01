"""doc.* as agents read it: current passages of datasets that may be used now, with their legal status."""
from __future__ import annotations

from psycopg import Connection

from mi.retrieval.application.ports import Row
from mi.retrieval.infrastructure.postgres.plain_rows import fetch

_CHUNKS = """
SELECT c.chunk_id, c.text, c.page_from, c.page_to, c.section_path, x.title, x.canonical_url, x.doc_type,
       x.published_at, d.dataset_code, v.content_retention::text AS retention,
       x.doc_number, doc.legal_status(x.doc_number, %s::date) AS legal_status,
       ls.title AS legal_title, ls.effective_from, ls.in_force_until, ls.repealed_by, ls.amended_by,
       COALESCE(r.may_quote, false) AS may_quote, r.excerpt_max_chars,
       (SELECT e.evidence_id FROM evidence.evidence_items e WHERE e.kind = 'chunk' AND e.target_id = c.chunk_id
         ORDER BY e.created_at LIMIT 1) AS evidence_id
FROM doc.document_chunks c
JOIN doc.document_versions v ON v.version_id = c.version_id AND v.is_current
JOIN doc.documents x ON x.document_id = v.document_id
JOIN catalog.source_datasets d ON d.dataset_id = x.dataset_id
LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
LEFT JOIN doc.v_legal_status ls ON ls.doc_number = x.doc_number
WHERE c.chunk_id = ANY(%s::uuid[]) AND catalog.can_fetch(d.dataset_id) AND v.injection_risk <> 'high'"""

# A row begins with its chapter or heading, or with "ex" and either when it holds for a part only. A long chapter goes
# on in chunks that have it in their section alone. A passage that names the heading itself comes before the others.
_RULE_CHUNKS = """
SELECT c.chunk_id FROM doc.document_chunks c
JOIN doc.document_versions v ON v.version_id = c.version_id AND v.is_current
CROSS JOIN LATERAL (SELECT c.text ~ %(chapter)s AS begins, c.text ~ %(heading)s AS named,
                           array_to_string(c.section_path, E'\\n') ~ %(chapter)s AS within) AS rule
WHERE v.document_id = ANY(%(ids)s::uuid[]) AND (begins OR within OR c.text ~ %(heading_row)s)
ORDER BY named DESC, begins DESC, length(c.text), c.chunk_no LIMIT 10"""


class PostgresPassages:
    def __init__(self, conn: Connection):
        self._conn = conn

    def chunks(self, chunk_ids: list[str], as_of: str) -> dict[str, Row]:
        if not chunk_ids:
            return {}
        return {row["chunk_id"]: row for row in fetch(self._conn, _CHUNKS, (as_of, chunk_ids))}

    def rule_chunks(self, document_ids: list[str], hs_code: str) -> list[str]:
        row = r"(^|\n|\m[Ee]x\s+)"
        heading = rf"{hs_code[:2]}\.?{hs_code[2:4]}(?!\d)"
        labels = {"chapter": rf"{row}(Chương|CHƯƠNG|Chapter|CHAPTER)\s*0?{int(hs_code[:2])}(?!\d)",
                  "heading": rf"(?<![\d.]){heading}", "heading_row": row + heading}
        return [str(r[0]) for r in self._conn.execute(_RULE_CHUNKS, labels | {"ids": document_ids}).fetchall()]

    def documents_of_agreement(self, agreement: str) -> list[str]:
        return [str(r[0]) for r in self._conn.execute(
            """SELECT x.document_id FROM doc.documents x JOIN doc.legal_register g ON g.doc_number = x.doc_number
               WHERE upper(g.agreement) = %s""", (agreement,)).fetchall()]

    def documents_numbered(self, doc_number: str) -> list[str]:
        return [str(r[0]) for r in self._conn.execute(
            "SELECT document_id FROM doc.documents WHERE doc_number = %s", (doc_number,)).fetchall()]

    def loaded_numbers(self, doc_numbers: list[str]) -> set[str]:
        return {r[0] for r in self._conn.execute(
            "SELECT DISTINCT doc_number FROM doc.documents WHERE doc_number = ANY(%s)", (doc_numbers,)).fetchall()}

    def amendments(self, doc_number: str, as_of: str) -> list[tuple[str, str, str]]:
        return self._conn.execute(
            """SELECT r.from_doc, r.relation, r.to_doc FROM doc.legal_relations r
               JOIN doc.legal_register g ON g.doc_number = r.from_doc
               WHERE r.relation IN ('amends', 'corrects') AND %s IN (r.from_doc, r.to_doc)
                 AND COALESCE(r.effective_on, g.effective_from) <= %s::date
               ORDER BY r.from_doc""", (doc_number, as_of)).fetchall()

    def legal_status(self, doc_number: str, as_of: str) -> str:
        return self._conn.execute("SELECT doc.legal_status(%s, %s::date)", (doc_number, as_of)).fetchone()[0]
