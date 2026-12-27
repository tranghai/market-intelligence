"""The connection for reading data."""
from __future__ import annotations

import psycopg


def connect_gateway(dsn: str, tenant_id: str = "") -> psycopg.Connection:
    """For agents: a login that acts as mi_app, so row-level security limits the rows to shared data and the
    tenant's own."""
    conn = psycopg.connect(dsn, autocommit=True)
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant_id,))
    return conn
