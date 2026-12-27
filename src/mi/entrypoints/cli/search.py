"""Search the documents the way an agent does, with the legal status and evidence of each hit.

  python -m mi search "quy tắc xuất xứ hàng dệt may EVFTA"
  python -m mi search "rules of origin for coffee" --k 3 --dataset VN_LEGAL_FTA_TEXTS

Reads .env: MI_GATEWAY_DSN, MI_QDRANT_URL, MI_QDRANT_COLLECTION, MI_EMBEDDER."""
from __future__ import annotations

import argparse

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("query")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--dataset")


def run(args: argparse.Namespace, settings: Settings) -> int:
    with bootstrap.gateway_connection(settings) as conn:
        tools = bootstrap.retrieval_tools(conn, bootstrap.search_parts(settings), settings.tenant_id)
        hits = tools.search_documents(args.query, args.k, dataset=args.dataset)
    if not hits:
        print("no hits")
    for i, h in enumerate(hits, 1):
        pages = "-".join(str(p) for p in dict.fromkeys(h["pages"]) if p is not None) or "?"
        status = f"  [{h['legal_status']}]" if h["legal_status"] else ""
        print(f"{i}. {h['title']}  (trang {pages})  {h['section']}{status}")
        print(f"   evidence_id {h['evidence_id']}  score {h['score']:.4f}")
        print(f"   {(h['text'] or '').replace(chr(10), ' ')[:300]}")
    return 0
