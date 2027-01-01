"""research.memory_items: what a person asked to be remembered. Row-level security keeps the tenant apart; the user is
given."""
from __future__ import annotations

import json
from uuid import UUID

from psycopg import Connection

from mi.harness.domain.follow_up import Note

_NAMESPACE = "user_note"

_ALL = """
SELECT memory_id, value->>'text' FROM research.memory_items
WHERE namespace = %s AND user_id = %s ORDER BY updated_at, memory_id"""

_ADD = """
INSERT INTO research.memory_items (tenant_id, user_id, namespace, key, value)
VALUES (core.current_tenant(), %s, %s, gen_random_uuid()::text, %s)"""

_FORGET = "DELETE FROM research.memory_items WHERE memory_id = %s AND namespace = %s AND user_id = %s"


class PostgresMemory:
    def __init__(self, conn: Connection, user_id: str):
        self._conn, self._user = conn, UUID(user_id)

    def notes(self) -> list[Note]:
        return [Note(str(note_id), text) for note_id, text in self._conn.execute(_ALL, (_NAMESPACE, self._user))]

    def add(self, text: str) -> None:
        self._conn.execute(_ADD, (self._user, _NAMESPACE, json.dumps({"text": text})))

    def forget(self, note: Note) -> None:
        self._conn.execute(_FORGET, (note.id, _NAMESPACE, self._user))
