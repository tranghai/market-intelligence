"""obs.* as agents read it: only datasets that may be used now, each number with its evidence id."""
from __future__ import annotations

import json
from typing import Any

from psycopg import Connection

from mi.retrieval.application.ports import IndicatorQuery, PeriodFilter, Row, TradeQuery
from mi.retrieval.infrastructure.postgres.plain_rows import fetch

_DATASETS = """
SELECT d.dataset_code, d.name, d.description, s.source_code, s.publisher, d.frequency,
       d.content_retention::text AS retention, COALESCE(r.may_quote, false) AS may_quote,
       r.excerpt_max_chars, COALESCE(r.cite_only, false) AS cite_only,
       COALESCE(r.attribution_required, true) AS attribution_required,
       (SELECT min(t.period_start) FROM obs.trade_flows t
         WHERE t.dataset_id = d.dataset_id AND t.is_latest) AS trade_from,
       (SELECT max(t.period_end) FROM obs.trade_flows t
         WHERE t.dataset_id = d.dataset_id AND t.is_latest) AS trade_to,
       (SELECT min(o.period_start) FROM obs.indicator_observations o
         WHERE o.dataset_id = d.dataset_id AND o.is_latest) AS indicator_from,
       (SELECT max(o.period_end) FROM obs.indicator_observations o
         WHERE o.dataset_id = d.dataset_id AND o.is_latest) AS indicator_to,
       (SELECT count(*) FROM doc.documents x WHERE x.dataset_id = d.dataset_id) AS documents
FROM catalog.source_datasets d
JOIN catalog.data_sources s ON s.source_id = d.source_id
LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
WHERE catalog.can_fetch(d.dataset_id)
  AND (%(t)s::text IS NULL OR d.dataset_code ILIKE %(p)s OR d.name ILIKE %(p)s OR d.description ILIKE %(p)s)
ORDER BY d.dataset_code"""

_TRADE = """
SELECT d.dataset_code, rg.code AS reporter, pg.code AS partner, pg.name_vi AS partner_name, t.flow_code AS flow,
       c.system_code AS commodity_system, c.code AS commodity, c.name_vi AS commodity_name,
       pc.code AS commodity_parent,
       t.period_start, t.period_end, t.frequency, t.dimensions, t.trade_value_usd AS value_usd,
       t.net_weight_kg, t.qty AS quantity, t.qty_unit_code AS quantity_unit, t.is_preliminary,
       rel.release_date, t.revision_no,
       (SELECT e.evidence_id FROM evidence.evidence_items e
         WHERE e.kind = 'trade_flow' AND e.target_id = t.flow_id ORDER BY e.created_at DESC LIMIT 1) AS evidence_id
FROM obs.trade_flows t
JOIN catalog.source_datasets d ON d.dataset_id = t.dataset_id
JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id AND rg.code = %(rep)s
JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
JOIN ref.classification_codes c ON c.class_id = t.class_id
LEFT JOIN ref.classification_codes pc ON pc.class_id = c.parent_class_id
JOIN obs.dataset_releases rel ON rel.release_id = t.release_id
WHERE t.is_latest AND catalog.can_fetch(d.dataset_id){where}
ORDER BY t.period_start, d.dataset_code, pg.code, c.code, t.dimensions::text
LIMIT %(lim)s"""

_INDICATOR = """
SELECT d.dataset_code, i.indicator_code, i.name_vi AS indicator_name, g.code AS geo,
       o.period_start, o.period_end, o.frequency, o.dimensions, o.value, o.unit_code,
       o.is_estimate, rel.release_date, rel.is_preliminary, o.revision_no, s.publisher,
       o.source_locator->>'note' AS note,
       (SELECT e.evidence_id FROM evidence.evidence_items e
         WHERE e.kind = 'observation' AND e.target_id = o.observation_id
         ORDER BY e.created_at DESC LIMIT 1) AS evidence_id
FROM obs.indicator_observations o
JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
JOIN catalog.data_sources s ON s.source_id = d.source_id
JOIN ref.indicators i ON i.indicator_id = o.indicator_id
JOIN ref.geographies g ON g.geo_id = o.geo_id AND g.code = %(geo)s
JOIN obs.dataset_releases rel ON rel.release_id = o.release_id
WHERE o.is_latest AND catalog.can_fetch(d.dataset_id)
  AND (i.indicator_code = %(ind)s OR %(ind)s IN (SELECT value FROM jsonb_each_text(i.external_codes))){where}
ORDER BY o.period_start, d.dataset_code
LIMIT %(lim)s"""

_INDICATORS = """
SELECT i.indicator_code AS code, i.name_vi AS name, i.definition, u.unit_code AS unit, u.name_vi AS unit_name,
       i.sector_codes AS sectors, array_agg(DISTINCT g.code ORDER BY g.code) AS geos,
       min(o.period_start) AS period_from, max(o.period_end) AS period_to,
       (SELECT x.indicator_code FROM ref.indicators x WHERE x.growth_of = i.indicator_code) AS growth
FROM ref.indicators i
JOIN ref.units u ON u.unit_code = i.default_unit_code
JOIN obs.indicator_observations o ON o.indicator_id = i.indicator_id AND o.is_latest
JOIN ref.geographies g ON g.geo_id = o.geo_id
WHERE i.sector_codes && %s::text[] AND i.growth_of IS NULL AND catalog.can_fetch(o.dataset_id)
GROUP BY i.indicator_id, u.unit_code
ORDER BY i.topic, i.indicator_code"""


def _period(f: PeriodFilter, table: str) -> tuple[str, dict[str, Any]]:
    """(conditions, parameters) for the filters both tables share. table: the alias of the values' table."""
    where, params = "", {"lim": f.limit}
    for value, name, condition in ((f.frequency, "freq", f"{table}.frequency = %(freq)s"),
                                   (f.period_from, "pf", f"{table}.period_end >= %(pf)s::date"),
                                   (f.period_to, "pt", f"{table}.period_start <= %(pt)s::date"),
                                   (f.dataset, "ds", "d.dataset_code = %(ds)s")):
        if value:
            where += f" AND {condition}"
            params[name] = value
    if f.dimensions == {}:
        where += f" AND {table}.dimensions = '{{}}'::jsonb"
    elif f.dimensions != "any":
        where += f" AND {table}.dimensions @> %(dims)s::jsonb"
        params["dims"] = json.dumps(f.dimensions)
    return where, params


class PostgresMetrics:
    def __init__(self, conn: Connection):
        self._conn = conn

    def datasets(self, topic: str | None) -> list[Row]:
        return fetch(self._conn, _DATASETS, {"t": topic, "p": f"%{topic}%" if topic else None})

    def trade(self, query: TradeQuery) -> list[Row]:
        where, params = _period(query.period, "t")
        where += " AND t.flow_code = %(flow)s"
        params |= {"rep": query.reporter, "flow": query.flow}
        if query.partners:
            where += " AND pg.code = ANY(%(partner)s)"
            params["partner"] = query.partners
        if query.commodities:
            where += " AND c.code = ANY(%(cmd)s)"
            params["cmd"] = query.commodities
        return fetch(self._conn, _TRADE.format(where=where), params)

    def indicators(self, sectors: list[str]) -> list[Row]:
        return fetch(self._conn, _INDICATORS, (sectors,))

    def indicator(self, query: IndicatorQuery) -> list[Row]:
        where, params = _period(query.period, "o")
        return fetch(self._conn, _INDICATOR.format(where=where),
                     {**params, "ind": query.indicator, "geo": query.geo})
