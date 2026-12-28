"""Rules for searching the web, and the pages it brought, in the catalog and evidence tables."""
from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlsplit

from psycopg import Connection

from mi.retrieval.application.ports import WebPage, WebPolicy

DATASET, PROVIDER = "WEB_SEARCH", "tavily"

_POLICY = """
SELECT p.allow_domains, COALESCE(p.daily_quota, 0), ops.calls_today(%s), r.excerpt_max_chars
FROM catalog.source_datasets d
JOIN catalog.access_policies p ON p.dataset_id = d.dataset_id
JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
WHERE d.dataset_code = %s AND catalog.can_fetch(d.dataset_id)"""

# Neither the page nor the excerpt is kept, only its address and fingerprint. The same excerpt found again is one row.
_PAGE = """
INSERT INTO ingest.raw_assets (dataset_id, object_key, sha256, content_type, byte_size, source_url, fetched_at)
SELECT dataset_id, 'web/' || %(sha)s, %(sha)s, 'text/plain', %(size)s, %(url)s, %(at)s
FROM catalog.source_datasets WHERE dataset_code = %(dataset)s
ON CONFLICT DO NOTHING"""

_EVIDENCE = """
INSERT INTO evidence.evidence_items
  (kind, target_id, raw_asset_id, dataset_id, locator, source_url, retrieved_at, content_hash,
   origin_publisher, origin_title)
SELECT 'raw_asset', a.raw_asset_id, a.raw_asset_id, a.dataset_id, %(locator)s, %(url)s, %(at)s, a.sha256,
       %(publisher)s, %(title)s
FROM ingest.raw_assets a WHERE a.object_key = 'web/' || %(sha)s
ON CONFLICT DO NOTHING"""

_KEPT = "SELECT evidence_id FROM evidence.evidence_items WHERE kind = 'raw_asset' AND content_hash = %(sha)s"


class PostgresWebEvidence:
    def __init__(self, conn: Connection):
        self._conn = conn

    def policy(self) -> WebPolicy | None:
        row = self._conn.execute(_POLICY, (PROVIDER, DATASET)).fetchone()
        return WebPolicy(tuple(row[0]), row[1], int(row[2]), row[3]) if row else None

    def record_search(self) -> None:
        self._conn.execute("INSERT INTO ops.api_usage (tenant_id, provider) VALUES (core.current_tenant(), %s)",
                           (PROVIDER,))

    def keep(self, page: WebPage, digest: str, retrieved_at: datetime) -> str:
        values = {"dataset": DATASET, "sha": digest, "size": len(page.text.encode()), "url": page.url,
                  "at": retrieved_at, "locator": json.dumps({"found_by": PROVIDER}), "title": page.title,
                  "publisher": urlsplit(page.url).hostname}
        with self._conn.transaction():
            self._conn.execute(_PAGE, values)
            self._conn.execute(_EVIDENCE, values)
            return str(self._conn.execute(_KEPT, values).fetchone()[0])
