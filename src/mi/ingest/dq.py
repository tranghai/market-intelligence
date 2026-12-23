"""Data quality checks run after loading and before commit. Draft by Claude, 2026-12-21.

Rules come from catalog.dq_rules (dataset rules plus global rules with dataset_id NULL).
A failed 'fail' rule rolls the load back and marks the run QUARANTINED; 'warn' rules are
recorded and the load stays. A rule code this module does not know is reported as skipped."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from mi.ingest.loader import LoadResult


@dataclass
class CheckResult:
    check_code: str
    severity: str          # rule severity: warn or fail
    outcome: str           # pass, warn or fail
    rows_checked: int
    rows_failed: int
    detail: dict[str, Any]


def load_rules(conn: Any, dataset_id: UUID) -> list[tuple[str, str, dict[str, Any]]]:
    return conn.execute(
        """SELECT check_code, severity::text, params FROM catalog.dq_rules
           WHERE is_active AND (dataset_id = %s OR dataset_id IS NULL) ORDER BY dataset_id NULLS LAST, check_code""",
        (dataset_id,)).fetchall()


def run_checks(conn: Any, dataset_id: UUID, run_id: UUID, kind: str, result: LoadResult,
               skipped_by_connector: list[dict[str, Any]]) -> tuple[list[CheckResult], list[str]]:
    """kind: 'indicator' or 'trade'. Returns (results, rule codes not implemented)."""
    table = "obs.indicator_observations" if kind == "indicator" else "obs.trade_flows"
    value_col = "value" if kind == "indicator" else "trade_value_usd"
    # Rows written by this run: their release came from this run or they point to this run's raw assets.
    this_run = f"""FROM {table} x JOIN obs.dataset_releases r ON r.release_id = x.release_id
                  WHERE x.dataset_id = %(ds)s AND x.raw_asset_id IN
                    (SELECT raw_asset_id FROM ingest.raw_fetch_events WHERE run_id = %(run)s AND raw_asset_id IS NOT NULL)
                    AND x.is_latest"""
    p = {"ds": dataset_id, "run": run_id}
    written = result.new + result.revised
    out: list[CheckResult] = []
    unknown: list[str] = []

    def add(code: str, sev: str, failed: int, checked: int, detail: dict[str, Any] | None = None) -> None:
        outcome = "pass" if failed == 0 else sev
        out.append(CheckResult(code, sev, outcome, checked, failed, detail or {}))

    for code, sev, params in load_rules(conn, dataset_id):
        params = params or {}
        if code == "value_non_negative":
            skip_units = list(params.get("except_units") or []) if kind == "indicator" else []
            extra = " AND x.unit_code <> ALL(%(exu)s)" if skip_units else ""
            n = conn.execute(f"SELECT count(*) {this_run} AND x.{value_col} < 0{extra}",
                             {**p, "exu": skip_units}).fetchone()[0]
            add(code, sev, n, written, {"except_units": skip_units} if skip_units else None)
        elif code == "unit_present":
            if kind == "indicator":
                n = conn.execute(f"SELECT count(*) {this_run} AND x.unit_code IS NULL", p).fetchone()[0]
                add(code, sev, n, written)
            else:
                add(code, sev, 0, written, {"note": "trade values are USD by definition"})
        elif code == "period_valid":
            n = conn.execute(f"SELECT count(*) {this_run} AND x.period_end < x.period_start", p).fetchone()[0]
            add(code, sev, n, written)
        elif code == "provenance":
            n = conn.execute(f"SELECT count(*) {this_run} AND (x.raw_asset_id IS NULL OR x.release_id IS NULL)",
                             p).fetchone()[0]
            add(code, sev, n, written)
        elif code == "one_latest_per_grain":
            if kind == "indicator":
                n = conn.execute("SELECT count(*) FROM obs.v_latest_conflicts WHERE dataset_id = %(ds)s", p).fetchone()[0]
            else:
                n = conn.execute("""SELECT count(*) FROM (SELECT 1 FROM obs.trade_flows WHERE dataset_id = %(ds)s AND is_latest
                                    GROUP BY reporter_geo_id, partner_geo_id, flow_code, class_id, dimensions_hash,
                                             period_start, frequency HAVING count(*) > 1) c""", p).fetchone()[0]
            add(code, sev, n, written)
        elif code == "revision_jump":
            limit = float(params.get("max_change_pct", 10)) / 100
            jumps = [j for j in result.revision_jumps
                     if j["old"] not in (None, 0) and j["new"] is not None
                     and abs(float(j["new"]) / float(j["old"]) - 1) > limit]
            add(code, sev, len(jumps), result.revised, {"examples": [{k: str(v) for k, v in j.items()} for j in jumps[:5]]})
        elif code == "preview_cap_not_hit":
            hits = [s for s in skipped_by_connector if s.get("reason") == "preview_truncated"]
            add(code, sev, len(hits), written, {"calls_cut_off": hits[:5]})
        elif code == "unmapped_group":
            miss = [s for s in skipped_by_connector if s.get("reason") == "unknown_group"]
            add(code, sev, len(miss), written + len(miss), {"examples": miss[:5]})
        elif code == "groups_le_total":
            if kind != "trade":
                continue
            tol = float(params.get("tolerance_pct", 0.5)) / 100
            # Every block this run touched, read from the latest rows: groups against the total of the same
            # partner, flow, period and dimensions. An item whose parent group is in the block is left out
            # (fabrics are part of textiles in the export tables, and a group of their own for imports).
            checked, over, examples = conn.execute(f"""
                WITH touched AS (SELECT DISTINCT x.partner_geo_id, x.flow_code, x.period_start, x.frequency,
                                        x.dimensions {this_run}),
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
                                'period_start', a.period_start, 'frequency', a.frequency, 'dimensions', a.dimensions, 'groups', a.groups,
                                'total', a.total)) FILTER (WHERE groups > total * (1 + %(tol)s)), '[]')
                FROM agg a JOIN ref.geographies g ON g.geo_id = a.partner_geo_id""",
                {**p, "tol": tol}).fetchone()
            add(code, sev, over, checked, {"examples": (examples or [])[:5]})
        elif code == "partner_code_known":
            miss = [s for s in result.skipped if s["reason"] in ("unknown_reporter", "unknown_partner")]
            miss += [s for s in skipped_by_connector if s.get("reason") == "missing_iso"]
            add(code, sev, len(miss), written + len(miss), {"examples": miss[:5]})
        elif code == "single_country":
            geo = params.get("geo", "VNM")
            n = conn.execute(f"""SELECT count(*) {this_run} AND x.geo_id NOT IN
                                 (SELECT geo_id FROM ref.geographies WHERE code = %(geo)s)""",
                             {**p, "geo": geo}).fetchone()[0] if kind == "indicator" else 0
            add(code, sev, n, written)
        else:
            unknown.append(code)
    return out, unknown
