"""Compare a registry YAML file with the catalog tables (read only).

Draft by Claude, 2026-12-17. Prints one line per difference and exits 1 if
there is any, so it can run in CI after the build. It never writes to the
database: a change to the catalog still goes through a migration or seed file,
and approval still goes through catalog.approve_dataset(...).

    python scripts/registry_diff.py registry/w1_export.yaml

Connection: the usual libpq settings (PGHOST, PGPORT, PGDATABASE, PGUSER,
PGPASSWORD). Any role that can read the catalog schema works.
"""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import psycopg
import yaml

SQL = """
SELECT d.dataset_code, s.source_code, d.access_method::text, d.endpoint, d.frequency,
       d.schedule_cron, l.code AS license, d.content_retention::text,
       d.release_lag_days, d.freshness_sla_days, d.license_status::text,
       p.allow_domains, p.min_interval_s, p.daily_quota,
       r.may_embed, r.excerpt_max_chars, r.cite_only,
       c.connector_class
FROM catalog.source_datasets d
JOIN catalog.data_sources s USING (source_id)
LEFT JOIN catalog.licenses l USING (license_id)
LEFT JOIN catalog.access_policies p USING (dataset_id)
LEFT JOIN catalog.dataset_rights r USING (dataset_id)
LEFT JOIN catalog.connector_configs c USING (dataset_id)
WHERE d.dataset_code = ANY(%s)
"""

FIELDS = ["source_code", "access_method", "endpoint", "frequency", "schedule_cron", "license",
          "content_retention", "release_lag_days", "freshness_sla_days"]


def norm(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, list):
        return sorted(v)
    return v


def main(path: str) -> int:
    reg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    wanted = {d["dataset_code"]: d for d in reg.get("datasets", [])}
    with psycopg.connect() as conn:
        rows = conn.execute(SQL, (list(wanted),)).fetchall()
        cols = [c.name for c in conn.execute(SQL, ([],)).description]
    found = {r[0]: dict(zip(cols, r)) for r in rows}

    diffs: list[str] = []
    for code, want in wanted.items():
        have = found.get(code)
        if have is None:
            diffs.append(f"{code}: in the registry but not in catalog.source_datasets")
            continue
        for f in FIELDS:
            if norm(want.get(f)) != norm(have.get(f)):
                diffs.append(f"{code}.{f}: registry={want.get(f)!r} catalog={have.get(f)!r}")
        pol = want.get("policy") or {}
        for f in ("allow_domains", "min_interval_s", "daily_quota"):
            if f in pol and norm(pol[f]) != norm(have.get(f)):
                diffs.append(f"{code}.policy.{f}: registry={pol[f]!r} catalog={have.get(f)!r}")
        for f, v in (want.get("rights") or {}).items():
            if norm(v) != norm(have.get(f)):
                diffs.append(f"{code}.rights.{f}: registry={v!r} catalog={have.get(f)!r}")
        if want.get("connector") and want["connector"] != have.get("connector_class"):
            diffs.append(f"{code}.connector: registry={want['connector']!r} catalog={have.get('connector_class')!r}")

    for line in diffs:
        print("DIFF", line)
    approved = sum(1 for h in found.values() if h["license_status"] == "APPROVED")
    print(f"{len(wanted)} datasets in the registry, {len(found)} in the catalog, "
          f"{approved} approved, {len(diffs)} differences")
    return 1 if diffs else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/registry_diff.py registry/<file>.yaml")
    sys.exit(main(sys.argv[1]))
