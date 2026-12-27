"""evidence.* as agents read it."""
from __future__ import annotations

from psycopg import Connection

from mi.retrieval.application.ports import Row
from mi.retrieval.infrastructure.postgres.plain_rows import fetch

_EVIDENCE = """
SELECT e.evidence_id, e.kind::text AS kind, e.target_id, e.locator, e.quote_excerpt,
       -- evidence is append-only: an address found after loading is on the document or the raw file
       CASE WHEN e.source_url IS NULL OR e.source_url LIKE 'file:%%' THEN COALESCE(
              (SELECT x.canonical_url FROM doc.document_chunks c JOIN doc.document_versions v USING (version_id)
                JOIN doc.documents x USING (document_id) WHERE e.kind = 'chunk' AND c.chunk_id = e.target_id),
              (SELECT a.source_url FROM ingest.raw_assets a WHERE a.raw_asset_id = e.raw_asset_id),
              e.source_url) ELSE e.source_url END AS source_url,
       e.source_published_at, e.retrieved_at,
       -- rows written before migration 0015 hold the draft name; they are append-only
       CASE WHEN e.origin_publisher LIKE '%%(VERIFY%%' THEN s.publisher ELSE e.origin_publisher END AS origin_publisher,
       e.origin_title, e.citation_hop, d.dataset_code, d.name AS dataset_name, s.publisher,
       COALESCE(r.may_quote, false) AS may_quote, COALESCE(r.cite_only, false) AS cite_only,
       COALESCE(r.attribution_required, true) AS attribution_required
FROM evidence.evidence_items e
JOIN catalog.source_datasets d ON d.dataset_id = e.dataset_id
JOIN catalog.data_sources s ON s.source_id = d.source_id
LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
WHERE e.evidence_id = %s AND catalog.can_fetch(d.dataset_id)"""

_TARGETS = {
    "trade_flow": """
SELECT t.trade_value_usd AS value_usd, t.net_weight_kg, t.period_start, t.period_end,
       t.frequency, t.dimensions, t.is_preliminary, t.is_latest, pg.code AS partner,
       c.code AS commodity, c.name_vi AS commodity_name
FROM obs.trade_flows t JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
JOIN ref.classification_codes c ON c.class_id = t.class_id WHERE t.flow_id = %s""",
    "chunk": """
SELECT x.title, c.page_from, c.page_to, c.section_path, v.is_current, x.doc_number,
       doc.legal_status(x.doc_number, current_date) AS legal_status_today,
       ls.effective_from, ls.in_force_until, ls.repealed_by, ls.amended_by,
       (SELECT g.issuer FROM doc.legal_register g WHERE g.doc_number = x.doc_number) AS issuer
FROM doc.document_chunks c JOIN doc.document_versions v USING (version_id)
JOIN doc.documents x USING (document_id)
LEFT JOIN doc.v_legal_status ls ON ls.doc_number = x.doc_number
WHERE c.chunk_id = %s""",
    "observation": """
SELECT o.value, o.unit_code, o.period_start, o.period_end, o.is_latest
FROM obs.indicator_observations o WHERE o.observation_id = %s""",
}


class PostgresEvidence:
    def __init__(self, conn: Connection):
        self._conn = conn

    def evidence(self, evidence_id: str) -> Row | None:
        rows = fetch(self._conn, _EVIDENCE, (evidence_id,))
        return rows[0] if rows else None

    def target(self, kind: str, target_id: str) -> Row:
        rows = fetch(self._conn, _TARGETS[kind], (target_id,)) if kind in _TARGETS else []
        return rows[0] if rows else {}
