"""The stores of an ingestion run on one connection."""
from __future__ import annotations

from psycopg import Connection

from mi.infrastructure.postgres.documents import PostgresDocuments
from mi.infrastructure.postgres.observations import PostgresObservations
from mi.infrastructure.postgres.quality import PostgresQuality
from mi.infrastructure.postgres.runs import PostgresRuns


class PostgresUnitOfWork:
    def __init__(self, conn: Connection):
        self._conn = conn
        self.runs = PostgresRuns(conn)
        self.observations = PostgresObservations(conn)
        self.quality = PostgresQuality(conn)
        self.documents = PostgresDocuments(conn)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()
