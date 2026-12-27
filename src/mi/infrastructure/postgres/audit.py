"""ops.audit_events: who read what through the gateway."""
from __future__ import annotations

import json
from typing import Any

from psycopg import Connection


def record_tool_call(conn: Connection, tool: str, args: dict[str, Any], rows: int, ms: int) -> None:
    with conn.transaction():          # a savepoint when the caller holds a transaction
        conn.execute("""INSERT INTO ops.audit_events (tenant_id, actor, action, object_type, detail)
                        VALUES (core.current_tenant(), 'agent:gateway', 'tool_call', %s, %s)""",
                     (tool, json.dumps({"args": args, "rows": rows, "ms": ms}, default=str)))
