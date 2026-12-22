"""Search the indexed documents: hybrid dense + sparse with RRF, then text and evidence from Postgres.
Draft by Claude, 2026-12-21.

  python -m mi.docs.search "quy tắc xuất xứ hàng dệt may EVFTA"
  python -m mi.docs.search "rules of origin for coffee" --k 3 --dataset VN_LEGAL_FTA_TEXTS

Only points whose licence is APPROVED, that are shared (or the tenant's), and that are not
marked as risky come back, as in infra/qdrant_collections.py. Each hit shows the document,
pages, section, the evidence id a citation would use, and the start of the text.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from mi.docs.embed import Embedder, get_embedder
from mi.env import load_dotenv


def search(client: Any, collection: str, embedder: Embedder, query: str, k: int = 5,
           dataset: str | None = None, tenant: str | None = None,
           document_ids: list[str] | None = None) -> list[Any]:
    """Hybrid search. document_ids keeps the search to those documents."""
    from qdrant_client import models

    v = embedder.embed([query])[0]
    must = [models.FieldCondition(key="license_status", match=models.MatchValue(value="APPROVED")),
            models.FieldCondition(key="tenant_scope", match=models.MatchAny(any=["shared"] + ([tenant] if tenant else [])))]
    if dataset:
        must.append(models.FieldCondition(key="dataset_code", match=models.MatchValue(value=dataset)))
    if document_ids is not None:
        must.append(models.FieldCondition(key="document_id", match=models.MatchAny(any=document_ids)))
    flt = models.Filter(must=must, must_not=[models.FieldCondition(key="injection_risk",
                                                                    match=models.MatchValue(value="high"))])
    limit = max(20, k * 4)
    return client.query_points(
        collection_name=collection,
        prefetch=[models.Prefetch(query=v.dense, using="dense", filter=flt, limit=limit),
                  models.Prefetch(query=models.SparseVector(indices=v.sparse_indices, values=v.sparse_values),
                                  using="sparse", filter=flt, limit=limit)],
        query=models.FusionQuery(fusion=models.Fusion.RRF), limit=k, with_payload=True,
    ).points


def with_evidence(conn: Any, points: list[Any]) -> list[dict[str, Any]]:
    out = []
    for p in points:
        row = conn.execute("""SELECT c.text, e.evidence_id, e.source_url FROM doc.document_chunks c
                              LEFT JOIN evidence.evidence_items e ON e.kind = 'chunk' AND e.target_id = c.chunk_id
                              WHERE c.chunk_id = %s ORDER BY e.created_at LIMIT 1""", (p.id,)).fetchone()
        pl = p.payload or {}
        out.append({"score": p.score, "chunk_id": str(p.id), "title": pl.get("title"),
                    "pages": (pl.get("page_from"), pl.get("page_to")), "section": " > ".join(pl.get("section_path") or []),
                    "evidence_id": str(row[1]) if row and row[1] else None, "source_url": row[2] if row else None,
                    "text": row[0] if row else None})
    conn.commit()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--dataset")
    args = ap.parse_args(argv)
    load_dotenv(".env")
    import psycopg

    from mi.docs.index import qdrant_client

    dsn = os.environ.get("MI_INGEST_DSN") or f"dbname={os.environ.get('MI_DB', 'mi')}"
    hits = search(qdrant_client(), os.environ.get("MI_QDRANT_COLLECTION", "mi_chunks"), get_embedder(),
                  args.query, args.k, args.dataset)
    with psycopg.connect(dsn) as conn:
        rows = with_evidence(conn, hits)
    if not rows:
        print("no hits")
    for i, r in enumerate(rows, 1):
        pages = "-".join(str(x) for x in dict.fromkeys(r["pages"]) if x is not None) or "?"
        print(f"{i}. {r['title']}  (trang {pages})  {r['section']}")
        print(f"   evidence_id {r['evidence_id']}  score {r['score']:.4f}")
        print(f"   {(r['text'] or '').replace(chr(10), ' ')[:300]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
