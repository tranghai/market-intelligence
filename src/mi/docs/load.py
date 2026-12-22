"""Write parsed documents into doc.* with versions, chunk evidence and index jobs. Draft by Claude, 2026-12-21.

Rules:
  * a document is (dataset, canonical_url); its current version is the one is_current;
  * the same text again (same text_sha256) adds nothing, unless it was split by an older chunker
    ("+chunk2" in document_versions.parser): then it is a new version with new chunks;
  * a file loaded without its address (canonical_url "file:name") and given again with one keeps its
    document: the address is filled in, and no second copy is made;
  * new text adds version_no + 1, turns the old version's is_current off, and queues the old
    chunks for deletion from Qdrant (ops.index_outbox, op delete);
  * every new chunk gets an evidence row (kind chunk) with its pages, section and character span,
    and a quote cut to the dataset's excerpt limit (none if quoting is not allowed);
  * the new chunks are queued for the indexer (op upsert); nothing here talks to Qdrant.
Chunk text follows the dataset's retention: full_text keeps it, excerpt_only keeps it only if it
is within the excerpt limit (the connector already cut it), metadata_only keeps none.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Any
from uuid import UUID

from mi.connectors.contract import DocumentItem

COLLECTION = "mi_chunks_v1"


@dataclass
class DocLoadResult:
    new_documents: int = 0
    new_versions: int = 0
    unchanged: int = 0
    chunks: int = 0


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _chunker(parser: str | None) -> str:
    m = re.search(r"\+chunk(\d+)$", parser or "")
    return m.group(1) if m else ""


def _same_file(conn: Any, dataset_id: UUID, asset_id: UUID, url: str) -> UUID | None:
    """The document already holding this exact file, when one of the two addresses is only a file name."""
    row = conn.execute("""SELECT d.document_id FROM doc.documents d
                          JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current
                          WHERE d.dataset_id = %s AND v.raw_asset_id = %s
                            AND (d.canonical_url LIKE 'file:%%' OR %s LIKE 'file:%%')
                          ORDER BY d.canonical_url LIKE 'file:%%', d.document_id LIMIT 1""",
                       (dataset_id, asset_id, url)).fetchone()
    return row[0] if row else None


def load_documents(conn: Any, dataset_id: UUID, items: list[tuple[DocumentItem, UUID, date]],
                   embedding_model: str) -> DocLoadResult:
    """items: (document, raw_asset_id, release_date). Runs inside the caller's transaction."""
    res = DocLoadResult()
    if not items:
        return res
    retention, maxlen, may_quote, may_embed = conn.execute(
        """SELECT d.content_retention::text, COALESCE(r.excerpt_max_chars, 300), COALESCE(r.may_quote, false),
                  COALESCE(r.may_embed, false)
           FROM catalog.source_datasets d LEFT JOIN catalog.dataset_rights r USING (dataset_id)
           WHERE d.dataset_id = %s""", (dataset_id,)).fetchone()
    for doc, asset_id, rel_date in items:
        row = conn.execute("SELECT document_id FROM doc.documents WHERE dataset_id = %s AND canonical_url = %s",
                           (dataset_id, doc.canonical_url)).fetchone()
        document_id = row[0] if row else _same_file(conn, dataset_id, asset_id, doc.canonical_url)
        if document_id:
            if not doc.canonical_url.startswith("file:"):
                conn.execute("UPDATE doc.documents SET canonical_url = %s WHERE document_id = %s AND canonical_url <> %s",
                             (doc.canonical_url, document_id, doc.canonical_url))
            conn.execute("""UPDATE doc.documents SET title = COALESCE(%s, title), publisher = COALESCE(%s, publisher),
                            published_at = COALESCE(%s, published_at), doc_number = COALESCE(%s, doc_number)
                            WHERE document_id = %s""",
                         (doc.title, doc.publisher, doc.published_at, doc.doc_number, document_id))
        else:
            document_id = conn.execute(
                """INSERT INTO doc.documents (dataset_id, canonical_url, title, doc_type, publisher, language,
                                              published_at, sector_codes, doc_number)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING document_id""",
                (dataset_id, doc.canonical_url, doc.title, doc.doc_type, doc.publisher, doc.language,
                 doc.published_at, doc.sector_codes, doc.doc_number)).fetchone()[0]
            res.new_documents += 1
        cur = conn.execute("""SELECT version_id, version_no, text_sha256, parser FROM doc.document_versions
                              WHERE document_id = %s AND is_current""", (document_id,)).fetchone()
        if cur and cur[2] == doc.text_sha256 and _chunker(cur[3]) == _chunker(doc.parser):
            res.unchanged += 1
            continue
        if cur:
            conn.execute("UPDATE doc.document_versions SET is_current = false WHERE version_id = %s", (cur[0],))
            old = [r[0] for r in conn.execute("SELECT chunk_id FROM doc.document_chunks WHERE version_id = %s",
                                              (cur[0],)).fetchall()]
            if old:
                conn.execute("""INSERT INTO ops.index_outbox (op, version_id, chunk_ids, reason)
                                VALUES ('delete', %s, %s, 'new_version')""", (cur[0], old))
        version_id = conn.execute(
            """INSERT INTO doc.document_versions (document_id, version_no, raw_asset_id, content_retention,
                                                  text_sha256, parser, injection_risk, page_count, is_current)
               VALUES (%s, %s, %s, %s::catalog.content_retention, %s, %s, %s::doc.injection_risk, %s, true)
               RETURNING version_id""",
            (document_id, (cur[1] + 1) if cur else 1, asset_id, retention, doc.text_sha256, doc.parser,
             doc.injection_risk, doc.page_count)).fetchone()[0]
        res.new_versions += 1
        fetched_at, source_url = conn.execute("SELECT fetched_at, source_url FROM ingest.raw_assets WHERE raw_asset_id = %s",
                                              (asset_id,)).fetchone()
        published = doc.published_at or (datetime.combine(rel_date, time(), timezone.utc) if rel_date else None)
        chunk_ids = []
        for no, ch in enumerate(doc.chunks):
            text = ch.text
            if retention == "metadata_only" or (retention == "excerpt_only" and text and len(text) > maxlen):
                text = None if retention == "metadata_only" else text[:maxlen]
            digest = _sha(ch.text or "")
            chunk_id = conn.execute(
                """INSERT INTO doc.document_chunks (version_id, chunk_no, text, text_sha256, token_count, page_from,
                                                    page_to, section_path, char_start, char_end, embedding_model,
                                                    qdrant_collection)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING chunk_id""",
                (version_id, no, text, digest, len((ch.text or "").split()), ch.page_from, ch.page_to,
                 ch.section_path, ch.char_start, ch.char_end, embedding_model, COLLECTION)).fetchone()[0]
            chunk_ids.append(chunk_id)
            locator = {"chunk_no": no, "page_from": ch.page_from, "page_to": ch.page_to,
                       "section_path": ch.section_path, "chars": [ch.char_start, ch.char_end]}
            quote = text[:maxlen] if (text and may_quote and retention != "metadata_only") else None
            conn.execute(
                """INSERT INTO evidence.evidence_items (kind, target_id, raw_asset_id, dataset_id, locator,
                                                       quote_excerpt, source_url, source_published_at,
                                                       retrieved_at, content_hash)
                   VALUES ('chunk', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (kind, target_id, content_hash) DO NOTHING""",
                (chunk_id, asset_id, dataset_id, json.dumps(locator, ensure_ascii=False), quote,
                 doc.canonical_url if not doc.canonical_url.startswith("file:") else source_url,
                 published, fetched_at, digest))
        res.chunks += len(chunk_ids)
        if chunk_ids and may_embed and doc.injection_risk != "high":
            conn.execute("""INSERT INTO ops.index_outbox (op, version_id, chunk_ids, reason)
                            VALUES ('upsert', %s, %s, 'new_version')""", (version_id, chunk_ids))
    return res
