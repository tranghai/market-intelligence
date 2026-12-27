"""The connection for loading data."""
from __future__ import annotations

import psycopg


def connect_ingest(dsn: str) -> psycopg.Connection:
    """For runs: nothing is kept until commit."""
    return psycopg.connect(dsn)
