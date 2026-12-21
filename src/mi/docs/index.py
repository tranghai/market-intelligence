"""Index jobs from ops.index_outbox into Qdrant. Draft by Claude, 2026-12-21.

  python -m mi.docs.index            # every pending job
  python -m mi.docs.index --limit 5  # a few jobs, to try

Jobs: upsert embeds the chunks and writes them as points (point id = chunk_id, vectors
"dense" and "sparse", payload with the filters of infra/qdrant_collections.py and no text:
text is read from Postgres by chunk_id, so a withdrawal happens in one place); delete removes
points; update_payload changes the licence or retention fields of a version's points.
A job that fails keeps processed_at empty and records attempts and last_error, so the next
run tries it again. Reads .env: MI_INGEST_DSN, MI_QDRANT_URL (default http://localhost:6333),
MI_QDRANT_COLLECTION (default the alias mi_chunks), MI_EMBEDDER.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from mi.docs.embed import Embedder, get_embedder
from mi.env import load_dotenv

BATCH = 32

_CHUNKS_SQL = """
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
WHERE c.chunk_id = ANY(%s)
ORDER BY c.chunk_no
"""


def embed_input(title: str | None, section_path: list[str] | None, text: str) -> str:
    """What the model sees: title and section give a short chunk its context."""
    head = " > ".join([t for t in [title] + list(section_path or []) if t])
    return f"{head}\n{text}" if head else text


def payload_of(row: tuple[Any, ...], model: str) -> dict[str, Any]:
    (chunk_id, _text, page_from, page_to, section_path, chunk_no, version_id, retention, risk, document_id,
     title, doc_type, language, url, published_at, sectors, tenant_id, dataset_code, licence, source_code, _) = row
    return {
        "chunk_id": str(chunk_id), "document_id": str(document_id), "version_id": str(version_id),
        "chunk_no": chunk_no, "tenant_scope": str(tenant_id) if tenant_id else "shared",
        "dataset_code": dataset_code, "source_code": source_code, "doc_type": doc_type, "title": title,
        "canonical_url": url, "published_at": published_at.isoformat() if published_at else None,
        "language": language, "sector_codes": list(sectors or []), "geo_codes": [], "industry_codes": [],
        "page_from": page_from, "page_to": page_to, "section_path": list(section_path or []),
        "license_status": licence, "content_retention": retention, "injection_risk": risk, "embedding_model": model,
    }


def process(conn: Any, client: Any, collection: str, embedder: Embedder, limit: int | None = None) -> dict[str, int]:
    from qdrant_client import models

    jobs = conn.execute("""SELECT outbox_id, op, version_id, chunk_ids, payload_patch FROM ops.index_outbox
                           WHERE processed_at IS NULL ORDER BY outbox_id LIMIT %s""", (limit,)).fetchall()
    conn.commit()
    done = {"jobs": 0, "points": 0, "deleted": 0, "failed": 0, "skipped": 0}
    for outbox_id, op, version_id, chunk_ids, patch in jobs:
        note = None
        try:
            if op == "upsert":
                rows = conn.execute(_CHUNKS_SQL, (chunk_ids,)).fetchall()
                usable = [r for r in rows if r[1] and r[20] and r[8] != "high"]
                if len(usable) < len(rows):
                    note = f"{len(rows) - len(usable)} chunks not indexed (no text, embedding not allowed, or risky)"
                    done["skipped"] += len(rows) - len(usable)
                for i in range(0, len(usable), BATCH):
                    part = usable[i:i + BATCH]
                    vecs = embedder.embed([embed_input(r[10], r[4], r[1]) for r in part])
                    client.upsert(collection_name=collection, points=[
                        models.PointStruct(id=str(r[0]), payload=payload_of(r, embedder.name),
                                           vector={"dense": v.dense,
                                                   "sparse": models.SparseVector(indices=v.sparse_indices,
                                                                                 values=v.sparse_values)})
                        for r, v in zip(part, vecs)])
                    conn.execute("UPDATE doc.document_chunks SET indexed_at = now(), embedding_model = %s "
                                 "WHERE chunk_id = ANY(%s)", (embedder.name, [r[0] for r in part]))
                    done["points"] += len(part)
            elif op == "delete":
                if chunk_ids:
                    client.delete(collection_name=collection,
                                  points_selector=models.PointIdsList(points=[str(c) for c in chunk_ids]))
                    done["deleted"] += len(chunk_ids)
            elif op == "update_payload":
                client.set_payload(collection_name=collection, payload=patch or {},
                                   points=models.Filter(must=[models.FieldCondition(
                                       key="version_id", match=models.MatchValue(value=str(version_id)))]))
            conn.execute("UPDATE ops.index_outbox SET processed_at = now(), attempts = attempts + 1, last_error = %s "
                         "WHERE outbox_id = %s", (note, outbox_id))
            conn.commit()
            done["jobs"] += 1
        except Exception as exc:
            conn.rollback()
            conn.execute("UPDATE ops.index_outbox SET attempts = attempts + 1, last_error = %s WHERE outbox_id = %s",
                         (f"{type(exc).__name__}: {exc}"[:500], outbox_id))
            conn.commit()
            done["failed"] += 1
    return done


def qdrant_client() -> Any:
    from qdrant_client import QdrantClient
    return QdrantClient(url=os.environ.get("MI_QDRANT_URL", "http://localhost:6333"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args(argv)
    load_dotenv(".env")
    import psycopg

    dsn = os.environ.get("MI_INGEST_DSN") or f"dbname={os.environ.get('MI_DB', 'mi')}"
    collection = os.environ.get("MI_QDRANT_COLLECTION", "mi_chunks")
    with psycopg.connect(dsn) as conn:
        pending = conn.execute("SELECT count(*) FROM ops.index_outbox WHERE processed_at IS NULL").fetchone()[0]
        conn.commit()
        if not pending:
            print("nothing to index")
            return 0
        print(f"{pending} jobs waiting; loading the embedding model")
        done = process(conn, qdrant_client(), collection, get_embedder(), args.limit)
    print(f"jobs done {done['jobs']}, failed {done['failed']}; points written {done['points']}, "
          f"deleted {done['deleted']}, chunks left out {done['skipped']}")
    if done["failed"]:
        print("see ops.index_outbox.last_error for the failed jobs")
    return 1 if done["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
