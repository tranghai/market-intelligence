"""Names of commodity groups and countries, for turning words into codes."""
from __future__ import annotations

from psycopg import Connection

from mi.retrieval.application.ports import Row
from mi.retrieval.infrastructure.postgres.plain_rows import fetch

_COMMODITIES = """
SELECT 'commodity' AS kind, code, name_vi AS name FROM ref.classification_codes
WHERE name_vi IS NOT NULL AND (system_code = 'VN_CUSTOMS_GOODS' OR code = 'TOTAL') ORDER BY code"""

_PARTNERS = """
SELECT 'partner' AS kind, code, name_vi AS name FROM ref.geographies
WHERE code_system IN ('ISO3166', 'MI_AGG') AND valid_to IS NULL AND code <> 'VNM' ORDER BY code"""


class PostgresNames:
    def __init__(self, conn: Connection):
        self._conn = conn

    def names(self) -> dict[str, list[Row]]:
        return {"commodity": fetch(self._conn, _COMMODITIES, ()), "partner": fetch(self._conn, _PARTNERS, ())}
