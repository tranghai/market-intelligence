"""ops.security_events: what an agent was refused."""
from __future__ import annotations

import json
from typing import Any

from psycopg import Connection

SEVERITY = {"allowlist_block": "high", "budget_pause": "low"}


def record_security_event(conn: Connection, kind: str, detail: dict[str, Any]) -> None:
    conn.execute("""INSERT INTO ops.security_events (tenant_id, event_type, severity, detail)
                    VALUES (core.current_tenant(), %s, %s, %s)""", (kind, SEVERITY[kind], json.dumps(detail)))
