"""doc.legal_register and doc.legal_relations. The status of a text on a day is the database's doc.legal_status()."""
from __future__ import annotations

from datetime import date
from typing import Any

from psycopg import Connection

from mi.data_pipeline.application.ports.documents import RegisterStatus

FIELDS = ("title", "agreement", "issuer", "issued_on", "effective_from", "effective_to", "source_url", "note")


class PostgresLegalRegister:
    def __init__(self, conn: Connection):
        self._conn = conn

    def save(self, text: dict[str, Any]) -> None:
        self._conn.execute(
            f"""INSERT INTO doc.legal_register (doc_number, {', '.join(FIELDS)}) VALUES (%s{', %s' * len(FIELDS)})
                ON CONFLICT (doc_number) DO UPDATE SET {', '.join(f'{f} = EXCLUDED.{f}' for f in FIELDS)},
                  updated_at = now()
                WHERE ({', '.join(f'doc.legal_register.{f}' for f in FIELDS)})
                      IS DISTINCT FROM ({', '.join(f'EXCLUDED.{f}' for f in FIELDS)})""",  # noqa: S608 - names from FIELDS
            [text["doc_number"], *(text.get(f) for f in FIELDS)])

    def replace_relations(self, doc_number: str, relations: list[dict[str, Any]]) -> None:
        self._conn.execute("DELETE FROM doc.legal_relations WHERE from_doc = %s", (doc_number,))
        for r in relations:
            self._conn.execute("""INSERT INTO doc.legal_relations (from_doc, relation, to_doc, effective_on, note)
                                  VALUES (%s, %s, %s, %s, %s)""",
                               (doc_number, r["relation"], r["to_doc"], r.get("effective_on"), r.get("note")))

    def status(self, as_of: date) -> list[RegisterStatus]:
        return [RegisterStatus(*r) for r in self._conn.execute(
            """SELECT s.agreement, s.doc_number, doc.legal_status(s.doc_number, %s), s.effective_from,
                      s.in_force_until, array_to_string(s.repealed_by, ', '), array_to_string(s.amended_by, ', '),
                      (SELECT count(*) FROM doc.documents x WHERE x.doc_number = s.doc_number)
               FROM doc.v_legal_status s ORDER BY s.agreement, s.effective_from NULLS LAST, s.doc_number""",
            (as_of,)).fetchall()]

    def commit(self) -> None:
        self._conn.commit()
