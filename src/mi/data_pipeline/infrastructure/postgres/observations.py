"""Write parsed points into obs.* with releases and revisions.

Rules, the same as the export baseline loader (db/loaders/vn_export_baseline):
  * a grain is (dataset, indicator or flow keys, period); one row per grain is is_latest;
  * a value that did not change adds nothing;
  * a changed value adds revision_no + 1 and turns the old row's is_latest off;
  * a whole list (see SourceConnector) also replaces a row whose sentence, note, date or page was corrected, and
    turns is_latest off for the rows that left the list;
  * values are rounded to the stored scale (6 decimals for indicators, cents for trade values,
    grams for weights) before they are compared, so a source that sends more decimals than the
    column keeps (World Bank percentages, Comtrade values) does not read as revised on every run;
  * every latest row ends up with evidence: the printed row or sentence where there is one, else
    its raw file, release and keys (evidence.cover_numbers, migration 0014);
  * a release row (dataset, release_date, reference_period) is made only when rows are written.
Points whose codes are not in ref.* are returned as skipped, not guessed.
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID

from psycopg import Connection, Cursor

from mi.data_pipeline.domain.observations import IndicatorPoint, LoadResult, TradePoint

_IND_SQL = """
CREATE TEMP TABLE _ir ON COMMIT DROP AS
SELECT DISTINCT ON (p.ind_sys, p.ind_code, p.geo_sys, p.geo_code, p.period_start, p.period_end)
       p.*, i.indicator_id, COALESCE(p.unit_code, i.default_unit_code) AS unit, g.geo_id
FROM _ip p
LEFT JOIN ref.indicators i
  ON (p.ind_sys = 'code' AND i.indicator_code = p.ind_code)
  OR (p.ind_sys <> 'code' AND i.external_codes ->> p.ind_sys = p.ind_code)
LEFT JOIN LATERAL (SELECT geo_id FROM ref.geographies
                   WHERE code_system = p.geo_sys AND code = p.geo_code
                   ORDER BY valid_from DESC LIMIT 1) g ON true
ORDER BY p.ind_sys, p.ind_code, p.geo_sys, p.geo_code, p.period_start, p.period_end, p.seq DESC;

CREATE TEMP TABLE _if ON COMMIT DROP AS
SELECT r.*, cur.observation_id AS cur_id, cur.period_start AS cur_ps, cur.value AS cur_value,
       cur.revision_no AS cur_rev,
       (cur.observation_id IS NULL OR NOT cur.is_latest OR cur.value IS DISTINCT FROM r.value
        OR (%(whole_list)s AND (cur.source_locator IS DISTINCT FROM r.locator
                                OR cur.source_url IS DISTINCT FROM a.source_url))) AS changed
FROM _ir r
JOIN ingest.raw_assets a ON a.raw_asset_id = r.raw_asset_id
LEFT JOIN LATERAL (
  SELECT o.observation_id, o.period_start, o.value, o.revision_no, o.is_latest, o.source_locator, oa.source_url
  FROM obs.indicator_observations o
  JOIN ingest.raw_assets oa ON oa.raw_asset_id = o.raw_asset_id
  WHERE o.dataset_id = %(ds)s AND o.indicator_id = r.indicator_id AND o.geo_id = r.geo_id
    AND o.class_id IS NULL AND o.facility_id IS NULL AND o.company_id IS NULL
    AND o.dimensions = '{}'::jsonb AND o.period_start = r.period_start AND o.period_end = r.period_end
  ORDER BY o.revision_no DESC LIMIT 1) cur ON true
WHERE r.indicator_id IS NOT NULL AND r.geo_id IS NOT NULL AND r.unit IS NOT NULL;

INSERT INTO obs.dataset_releases (dataset_id, release_date, reference_period, raw_asset_id, run_id)
SELECT DISTINCT ON (release_date, ref_period) %(ds)s, release_date, ref_period, raw_asset_id, %(run)s
FROM _if WHERE changed
ON CONFLICT (dataset_id, release_date, reference_period) DO NOTHING;

UPDATE obs.indicator_observations o SET is_latest = false
FROM _if f WHERE o.observation_id = f.cur_id AND o.period_start = f.cur_ps AND f.changed;

INSERT INTO obs.indicator_observations
  (dataset_id, indicator_id, geo_id, period_start, period_end, frequency, value, unit_code,
   release_id, revision_no, is_latest, raw_asset_id, source_locator)
SELECT %(ds)s, f.indicator_id, f.geo_id, f.period_start, f.period_end, f.frequency, f.value, f.unit,
       rel.release_id, COALESCE(f.cur_rev + 1, 0), true, f.raw_asset_id, f.locator
FROM _if f
JOIN obs.dataset_releases rel
  ON rel.dataset_id = %(ds)s AND rel.release_date = f.release_date AND rel.reference_period = f.ref_period
WHERE f.changed;
"""

_RETIRE_MISSING_SQL = """
UPDATE obs.indicator_observations o SET is_latest = false
WHERE o.dataset_id = %(ds)s AND o.is_latest
  AND NOT EXISTS (SELECT 1 FROM _ir r WHERE r.indicator_id = o.indicator_id AND r.geo_id = o.geo_id
                  AND r.period_start = o.period_start AND r.period_end = o.period_end)"""

_TRADE_SQL = """
CREATE TEMP TABLE _tr ON COMMIT DROP AS
SELECT DISTINCT ON (p.rep_sys, p.rep_code, p.par_sys, p.par_code, p.flow_code, p.cmd_sys, p.cmd_code,
                    p.dims, p.period_start, p.frequency)
       p.*, rg.geo_id AS reporter_geo_id, pg.geo_id AS partner_geo_id, c.class_id
FROM _tp p
LEFT JOIN LATERAL (SELECT geo_id FROM ref.geographies WHERE code_system = p.rep_sys AND code = p.rep_code
                   ORDER BY valid_from DESC LIMIT 1) rg ON true
LEFT JOIN LATERAL (SELECT geo_id FROM ref.geographies WHERE code_system = p.par_sys AND code = p.par_code
                   ORDER BY valid_from DESC LIMIT 1) pg ON true
LEFT JOIN ref.classification_codes c ON c.system_code = p.cmd_sys AND c.code = p.cmd_code
ORDER BY p.rep_sys, p.rep_code, p.par_sys, p.par_code, p.flow_code, p.cmd_sys, p.cmd_code,
         p.dims, p.period_start, p.frequency, p.seq DESC;

CREATE TEMP TABLE _tf ON COMMIT DROP AS
SELECT r.*, cur.flow_id AS cur_id, cur.trade_value_usd AS cur_value, cur.revision_no AS cur_rev,
       -- A new row when the value or weight changed, or when official figures replace preliminary
       -- ones with the same value. Preliminary figures never replace official ones.
       (cur.flow_id IS NULL
        OR ((cur.trade_value_usd IS DISTINCT FROM r.value_usd OR cur.net_weight_kg IS DISTINCT FROM r.net_weight_kg
             OR cur.qty IS DISTINCT FROM r.qty
             OR (cur.is_preliminary AND NOT r.is_prelim))
            AND NOT (NOT cur.is_preliminary AND r.is_prelim))) AS changed
FROM _tr r
LEFT JOIN LATERAL (
  SELECT t.flow_id, t.trade_value_usd, t.net_weight_kg, t.qty, t.is_preliminary, t.revision_no FROM obs.trade_flows t
  WHERE t.dataset_id = %(ds)s AND t.reporter_geo_id = r.reporter_geo_id AND t.partner_geo_id = r.partner_geo_id
    AND t.flow_code = r.flow_code AND t.class_id = r.class_id AND t.period_start = r.period_start
    AND t.frequency = r.frequency AND t.dimensions = r.dims AND t.is_latest
  ORDER BY t.revision_no DESC LIMIT 1) cur ON true
WHERE r.reporter_geo_id IS NOT NULL AND r.partner_geo_id IS NOT NULL AND r.class_id IS NOT NULL;

INSERT INTO obs.dataset_releases (dataset_id, release_date, reference_period, raw_asset_id, run_id)
SELECT DISTINCT ON (release_date, ref_period) %(ds)s, release_date, ref_period, raw_asset_id, %(run)s
FROM _tf WHERE changed
ON CONFLICT (dataset_id, release_date, reference_period) DO NOTHING;

UPDATE obs.trade_flows t SET is_latest = false
FROM _tf f WHERE t.flow_id = f.cur_id AND f.changed;

INSERT INTO obs.trade_flows
  (dataset_id, reporter_geo_id, partner_geo_id, flow_code, class_id, period_start, period_end, frequency,
   trade_value_usd, net_weight_kg, release_id, revision_no, is_latest, raw_asset_id, dimensions, is_preliminary,
   qty, qty_unit_code)
SELECT %(ds)s, f.reporter_geo_id, f.partner_geo_id, f.flow_code, f.class_id, f.period_start, f.period_end,
       f.frequency, f.value_usd, f.net_weight_kg, rel.release_id, COALESCE(f.cur_rev + 1, 0), true, f.raw_asset_id,
       f.dims, f.is_prelim, f.qty, f.qty_unit
FROM _tf f
JOIN obs.dataset_releases rel
  ON rel.dataset_id = %(ds)s AND rel.release_date = f.release_date AND rel.reference_period = f.ref_period
WHERE f.changed;

-- The sentence or cell a value was read from, as evidence for citations (300 characters at most).
INSERT INTO evidence.evidence_items
  (kind, target_id, raw_asset_id, dataset_id, locator, quote_excerpt, source_url, retrieved_at, content_hash)
SELECT 'trade_flow', t.flow_id, f.raw_asset_id, %(ds)s, f.locator, left(f.quote, 300), a.source_url, a.fetched_at,
       encode(sha256(convert_to(f.quote, 'UTF8')), 'hex')
FROM _tf f
JOIN obs.trade_flows t
  ON t.dataset_id = %(ds)s AND t.reporter_geo_id = f.reporter_geo_id AND t.partner_geo_id = f.partner_geo_id
 AND t.flow_code = f.flow_code AND t.class_id = f.class_id AND t.period_start = f.period_start
 AND t.frequency = f.frequency AND t.dimensions = f.dims AND t.is_latest
JOIN ingest.raw_assets a ON a.raw_asset_id = f.raw_asset_id
WHERE f.quote IS NOT NULL
  -- Also when nothing changed: a printed row that confirms a stored value is better evidence for it.
  AND (f.changed OR (t.trade_value_usd IS NOT DISTINCT FROM f.value_usd
                     AND t.net_weight_kg IS NOT DISTINCT FROM f.net_weight_kg AND t.is_preliminary = f.is_prelim))
ON CONFLICT (kind, target_id, content_hash) DO NOTHING;
"""


def _run_script(cur: Cursor, sql: str, params: dict[str, Any]) -> None:
    for stmt in [s.strip() for s in sql.split(";\n") if s.strip()]:
        cur.execute(stmt, params if "%(" in stmt else None)


class PostgresObservations:
    def __init__(self, conn: Connection):
        self._conn = conn

    def load_indicators(self, dataset_id: UUID, run_id: UUID,
                        items: list[tuple[IndicatorPoint, UUID, date]], *, whole_list: bool) -> LoadResult:
        """items: (point, raw_asset_id, release_date). Runs inside the caller's transaction."""
        res = LoadResult()
        if not items:
            return res
        with self._conn.cursor() as cur:
            cur.execute("""CREATE TEMP TABLE _ip (seq int, ind_sys text, ind_code text, geo_sys text, geo_code text,
                           period_start date, period_end date, frequency text, value numeric(30,6), ref_period text,
                           unit_code text, locator jsonb, raw_asset_id uuid, release_date date) ON COMMIT DROP""")
            with cur.copy("COPY _ip FROM STDIN") as cp:
                for seq, (p, asset, rel_date) in enumerate(items):
                    cp.write_row((seq, p.indicator[0], p.indicator[1], p.geo[0], p.geo[1], p.period_start,
                                  p.period_end, p.frequency, p.value, p.reference_period, p.unit_code,
                                  json.dumps(p.locator), asset, rel_date))
            _run_script(cur, _IND_SQL, {"ds": dataset_id, "run": run_id, "whole_list": whole_list})
            if whole_list:
                res.retired = cur.execute(_RETIRE_MISSING_SQL, {"ds": dataset_id}).rowcount
            cur.execute("""SELECT ind_sys, ind_code, geo_sys, geo_code, period_start::text,
                                  indicator_id IS NULL, geo_id IS NULL, unit IS NULL
                           FROM _ir WHERE indicator_id IS NULL OR geo_id IS NULL OR unit IS NULL""")
            for ind_sys, ind_code, geo_sys, geo_code, ps, no_ind, no_geo, _ in cur.fetchall():
                reason = "unknown_indicator" if no_ind else "unknown_geo" if no_geo else "no_unit"
                res.skipped.append({"reason": reason, "indicator": f"{ind_sys}:{ind_code}",
                                    "geo": f"{geo_sys}:{geo_code}", "period_start": ps})
            cur.execute("""SELECT count(*) FILTER (WHERE cur_id IS NULL),
                                  count(*) FILTER (WHERE cur_id IS NOT NULL AND changed),
                                  count(*) FILTER (WHERE NOT changed) FROM _if""")
            res.new, res.revised, res.unchanged = cur.fetchone()
            cur.execute("""SELECT ind_code, geo_code, period_start::text, cur_value, value FROM _if
                           WHERE cur_id IS NOT NULL AND cur_value IS DISTINCT FROM value""")
            res.revision_jumps = [dict(zip(("indicator", "geo", "period_start", "old", "new"), r))
                                  for r in cur.fetchall()]
            cur.execute("SELECT evidence.cover_numbers(%s)", (dataset_id,))
        return res

    def load_trades(self, dataset_id: UUID, run_id: UUID,
                    items: list[tuple[TradePoint, UUID, date]]) -> LoadResult:
        res = LoadResult()
        if not items:
            return res
        with self._conn.cursor() as cur:
            cur.execute("""CREATE TEMP TABLE _tp (seq int, rep_sys text, rep_code text, par_sys text, par_code text,
                           flow_code text, cmd_sys text, cmd_code text, period_start date, period_end date,
                           frequency text, value_usd numeric(20,2), net_weight_kg numeric(20,3), ref_period text,
                           raw_asset_id uuid, release_date date, dims jsonb, is_prelim boolean, quote text,
                           locator jsonb, qty numeric(20,3), qty_unit text) ON COMMIT DROP""")
            with cur.copy("COPY _tp FROM STDIN") as cp:
                for seq, (p, asset, rel_date) in enumerate(items):
                    cp.write_row((seq, p.reporter[0], p.reporter[1], p.partner[0], p.partner[1], p.flow_code,
                                  p.commodity[0], p.commodity[1], p.period_start, p.period_end, p.frequency,
                                  p.value_usd, p.net_weight_kg, p.reference_period, asset, rel_date,
                                  json.dumps(p.dimensions, sort_keys=True), p.is_preliminary,
                                  p.locator.get("quote"), json.dumps(p.locator, default=str),
                                  p.quantity, p.quantity_unit))
            _run_script(cur, _TRADE_SQL, {"ds": dataset_id, "run": run_id})
            cur.execute("""SELECT rep_code, par_code, cmd_code, period_start::text,
                                  reporter_geo_id IS NULL, partner_geo_id IS NULL, class_id IS NULL
                           FROM _tr WHERE reporter_geo_id IS NULL OR partner_geo_id IS NULL OR class_id IS NULL""")
            for rep, par, cmd, ps, no_rep, no_par, _ in cur.fetchall():
                reason = "unknown_reporter" if no_rep else "unknown_partner" if no_par else "unknown_commodity"
                res.skipped.append({"reason": reason, "reporter": rep, "partner": par, "commodity": cmd,
                                    "period_start": ps})
            cur.execute("""SELECT count(*) FILTER (WHERE cur_id IS NULL),
                                  count(*) FILTER (WHERE cur_id IS NOT NULL AND changed),
                                  count(*) FILTER (WHERE cur_id IS NOT NULL AND NOT changed) FROM _tf""")
            res.new, res.revised, res.unchanged = cur.fetchone()
            cur.execute("""SELECT rep_code, par_code, cmd_code, period_start::text, cur_value, value_usd FROM _tf
                           WHERE cur_id IS NOT NULL AND changed AND cur_value IS DISTINCT FROM value_usd""")
            res.revision_jumps = [dict(zip(("reporter", "partner", "commodity", "period_start", "old", "new"), r))
                                  for r in cur.fetchall()]
            cur.execute("SELECT evidence.cover_numbers(%s)", (dataset_id,))
        return res

    def retire_preliminary_trade(self, dataset_code: str, *, partner: str, commodity: str, flow: str,
                                 period_start: date, frequency: str, dimensions: str) -> None:
        self._conn.execute(
            """UPDATE obs.trade_flows t SET is_latest = false
               FROM catalog.source_datasets d, ref.geographies g, ref.classification_codes c
               WHERE d.dataset_id = t.dataset_id AND d.dataset_code = %s AND g.geo_id = t.partner_geo_id
                 AND g.code = %s AND c.class_id = t.class_id AND c.code = %s AND t.flow_code = %s
                 AND t.period_start = %s AND t.frequency = %s AND t.dimensions = %s::jsonb
                 AND t.is_latest AND t.is_preliminary""",
            (dataset_code, partner, commodity, flow, period_start, frequency, dimensions))
