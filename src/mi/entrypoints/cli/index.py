"""Carry out the waiting index jobs: embed new chunks and write them to Qdrant, remove old ones.

  python -m mi index            # every pending job
  python -m mi index --limit 5  # a few jobs, to try

A job that fails stays in ops.index_outbox with its error, so the next run tries it again.
Reads .env: MI_INGEST_DSN, MI_QDRANT_URL, MI_QDRANT_COLLECTION, MI_EMBEDDER."""
from __future__ import annotations

import argparse

from mi.data_pipeline.application.index_documents import index_documents
from mi.data_pipeline.infrastructure.postgres.connection import connect_ingest
from mi.data_pipeline.infrastructure.postgres.index_queue import PostgresIndexQueue
from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=None)


def run(args: argparse.Namespace, settings: Settings) -> int:
    with connect_ingest(settings.ingest_dsn) as conn:
        queue = PostgresIndexQueue(conn)
        pending = queue.count_pending()
        if not pending:
            print("nothing to index")
            return 0
        print(f"{pending} jobs waiting; loading the embedding model")
        done = index_documents(queue, bootstrap.vector_index(settings), bootstrap.embedder(settings), args.limit)
    print(f"jobs done {done.jobs}, failed {done.failed}; points written {done.points}, "
          f"deleted {done.deleted}, chunks left out {done.skipped}")
    if done.failed:
        print("see ops.index_outbox.last_error for the failed jobs")
    return 1 if done.failed else 0
