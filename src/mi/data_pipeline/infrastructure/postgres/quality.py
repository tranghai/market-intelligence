"""Counts for the data quality rules, over the rows a run touched and before they are committed."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from psycopg import Connection

from mi.data_pipeline.domain.quality import QualityRule

_TABLE = {"indicator": "obs.indicator_observations", "trade": "obs.trade_flows"}
_VALUE = {"indicator": "value", "trade": "trade_value_usd"}

# Every block a run touched, read from the latest rows: groups against the total of the same partner, flow,
# period and dimensions. An item whose parent group is in the block is left out (fabrics are part of textiles
# in the export tables, and a group of their own for imports).
_GROUPS_OVER_TOTAL = """
WITH touched AS (SELECT DISTINCT x.partner_geo_id, x.flow_code, x.period_start, x.frequency, x.dimensions {this_run}),
agg AS (
  SELECT t.partner_geo_id, t.flow_code, t.period_start, t.frequency, t.dimensions,
         sum(f.trade_value_usd) FILTER (WHERE c.system_code = 'VN_CUSTOMS_GOODS'
                                        AND NOT EXISTS (
           SELECT 1 FROM obs.trade_flows pf
           WHERE pf.dataset_id = f.dataset_id AND pf.is_latest AND pf.class_id = c.parent_class_id
             AND pf.partner_geo_id = f.partner_geo_id AND pf.flow_code = f.flow_code
             AND pf.period_start = f.period_start AND pf.frequency = f.frequency
             AND pf.dimensions = f.dimensions)) AS groups,
         max(f.trade_value_usd) FILTER (WHERE c.system_code = 'HS2022' AND c.code = 'TOTAL') AS total
  FROM touched t
  JOIN obs.trade_flows f ON f.dataset_id = %(ds)s AND f.is_latest
   AND f.partner_geo_id = t.partner_geo_id AND f.flow_code = t.flow_code
   AND f.period_start = t.period_start AND f.frequency = t.frequency AND f.dimensions = t.dimensions
  JOIN ref.classification_codes c ON c.class_id = f.class_id
  GROUP BY 1, 2, 3, 4, 5)
SELECT count(*) FILTER (WHERE groups IS NOT NULL AND total IS NOT NULL),
       count(*) FILTER (WHERE groups > total * (1 + %(tol)s)),
       COALESCE(jsonb_agg(jsonb_build_object('partner', g.code, 'flow', a.flow_code,
                'period_start', a.period_start, 'frequency', a.frequency, 'dimensions', a.dimensions,
                'groups', a.groups, 'total', a.total)) FILTER (WHERE groups > total * (1 + %(tol)s)), '[]')
FROM agg a JOIN ref.geographies g ON g.geo_id = a.partner_geo_id"""


def _rows_of_run(kind: str) -> str:
    """FROM and WHERE of the latest rows that point to a file this run fetched."""
    return f"""FROM {_TABLE[kind]} x JOIN obs.dataset_releases r ON r.release_id = x.release_id
               WHERE x.dataset_id = %(ds)s AND x.is_latest AND x.raw_asset_id IN
                 (SELECT raw_asset_id FROM ingest.raw_fetch_events
                  WHERE run_id = %(run)s AND raw_asset_id IS NOT NULL)"""  # noqa: S608 - names from _TABLE


class PostgresQuality:
    def __init__(self, conn: Connection):
        self._conn = conn

    def rules(self, dataset_id: UUID) -> list[QualityRule]:
        return [QualityRule(code, severity, params or {}) for code, severity, params in self._conn.execute(
            """SELECT check_code, severity::text, params FROM catalog.dq_rules
               WHERE is_active AND (dataset_id = %s OR dataset_id IS NULL)
               ORDER BY dataset_id NULLS LAST, check_code""", (dataset_id,)).fetchall()]

    def _count(self, dataset_id: UUID, run_id: UUID, kind: str, condition: str, **params: Any) -> int:
        return self._conn.execute(f"SELECT count(*) {_rows_of_run(kind)} AND {condition}",
                                  {"ds": dataset_id, "run": run_id, **params}).fetchone()[0]

    def negative_values(self, dataset_id: UUID, run_id: UUID, kind: str, except_units: list[str]) -> int:
        condition = f"x.{_VALUE[kind]} < 0"
        if except_units:
            condition += " AND x.unit_code <> ALL(%(units)s)"
        return self._count(dataset_id, run_id, kind, condition, units=except_units)

    def without_unit(self, dataset_id: UUID, run_id: UUID) -> int:
        return self._count(dataset_id, run_id, "indicator", "x.unit_code IS NULL")

    def reversed_periods(self, dataset_id: UUID, run_id: UUID, kind: str) -> int:
        return self._count(dataset_id, run_id, kind, "x.period_end < x.period_start")

    def without_provenance(self, dataset_id: UUID, run_id: UUID, kind: str) -> int:
        return self._count(dataset_id, run_id, kind, "(x.raw_asset_id IS NULL OR x.release_id IS NULL)")

    def outside_country(self, dataset_id: UUID, run_id: UUID, geo: str) -> int:
        return self._count(dataset_id, run_id, "indicator",
                           "x.geo_id NOT IN (SELECT geo_id FROM ref.geographies WHERE code = %(geo)s)", geo=geo)

    def several_latest(self, dataset_id: UUID, kind: str) -> int:
        if kind == "indicator":
            sql = "SELECT count(*) FROM obs.v_latest_conflicts WHERE dataset_id = %s"
        else:
            sql = """SELECT count(*) FROM (SELECT 1 FROM obs.trade_flows WHERE dataset_id = %s AND is_latest
                     GROUP BY reporter_geo_id, partner_geo_id, flow_code, class_id, dimensions_hash,
                              period_start, frequency HAVING count(*) > 1) c"""
        return self._conn.execute(sql, (dataset_id,)).fetchone()[0]

    def groups_over_total(self, dataset_id: UUID, run_id: UUID,
                          tolerance: float) -> tuple[int, int, list[dict[str, Any]]]:
        return self._conn.execute(_GROUPS_OVER_TOTAL.format(this_run=_rows_of_run("trade")),
                                  {"ds": dataset_id, "run": run_id, "tol": tolerance}).fetchone()
