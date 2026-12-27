"""Tests on a database built by db/build_db.sh, after the export loader test (its made-up 2023 and 2025 values are
read here). PGDATABASE names it; without it they are skipped. The code runs with the rights it has in use:
mi_ingest for runs, mi_app for the gateway."""
import os

import psycopg
from qdrant_client import QdrantClient, models

from mi.data_pipeline.domain.ingestion import RunSummary
from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings
from mi.shared.infrastructure.embedding.hashing import DENSE_SIZE
from mi.shared.infrastructure.qdrant.vector_index import QdrantIndex

DB_READY = bool(os.environ.get("PGDATABASE"))
COLLECTION = "mi_chunks_v1"


def ingest_connection() -> psycopg.Connection:
    conn = psycopg.connect()
    conn.execute("SET ROLE mi_ingest")
    conn.commit()
    return conn


def gateway_connection() -> psycopg.Connection:
    conn = psycopg.connect(autocommit=True)
    conn.execute("SET ROLE mi_app")
    return conn


def approve(admin: psycopg.Connection, *dataset_codes: str) -> None:
    """admin: the table owner; only a person approves datasets in use."""
    admin.execute("INSERT INTO core.app_users (email, display_name) VALUES ('ingest-test@example.invalid', 'test') "
                  "ON CONFLICT (email) DO NOTHING")
    for code in dataset_codes:
        admin.execute("""SELECT catalog.approve_dataset(%s, (SELECT user_id FROM core.app_users
                         WHERE email = 'ingest-test@example.invalid'), 'APPROVED', 'https://example.invalid/terms', 'test')""",
                      (code,))
    admin.commit()


def run_dataset(conn: psycopg.Connection, code: str, store, override=None, env=None, **http_options) -> RunSummary:
    settings = Settings.from_env({"MI_EMBEDDER": "hash", **(env or {})})
    return bootstrap.dataset_runner(conn, store, settings, **http_options).run(code, config_override=override)


def memory_index() -> tuple[QdrantClient, QdrantIndex]:
    client = QdrantClient(":memory:")
    client.create_collection(COLLECTION,
                             vectors_config={"dense": models.VectorParams(size=DENSE_SIZE, distance=models.Distance.COSINE)},
                             sparse_vectors_config={"sparse": models.SparseVectorParams()})
    return client, QdrantIndex(client, COLLECTION)
