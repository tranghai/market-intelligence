"""Command line: run one or more datasets. Draft by Claude, 2026-12-21.

  python -m mi.ingest.run --dataset WB_WDI_TRADE_VN --dataset UNCOMTRADE_PARTNER_MIRROR
  python -m mi.ingest.run --all-api            # every approved dataset whose access method is api

Reads .env from the current folder. Database: MI_INGEST_DSN if set (for example
"host=localhost dbname=mi user=mi_ingest_login password=..."), otherwise the usual PG*
variables with dbname MI_DB. Raw files: MI_RAW_STORE=minio (default) or local.
Exit code 0 when every run SUCCEEDED or PARTIAL_SUCCESS, 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import sys

from mi.env import load_dotenv


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", action="append", default=[], help="dataset_code; repeat for several")
    ap.add_argument("--all-api", action="store_true", help="every approved dataset with access_method api")
    ap.add_argument("--store", choices=["minio", "local"], help="override MI_RAW_STORE")
    args = ap.parse_args(argv)

    load_dotenv(".env")
    if args.store:
        os.environ["MI_RAW_STORE"] = args.store
    import psycopg

    from mi.ingest.runner import run_dataset
    from mi.ingest.storage import store_from_env

    dsn = os.environ.get("MI_INGEST_DSN") or f"dbname={os.environ.get('MI_DB', 'mi')}"
    store = store_from_env()
    with psycopg.connect(dsn) as conn:
        codes = list(args.dataset)
        if args.all_api:
            codes += [r[0] for r in conn.execute(
                """SELECT dataset_code FROM catalog.source_datasets
                   WHERE access_method = 'api' AND catalog.can_fetch(dataset_id) ORDER BY dataset_code""").fetchall()]
            conn.commit()
        if not codes:
            ap.error("give --dataset or --all-api")
        ok = True
        for code in dict.fromkeys(codes):
            s = run_dataset(conn, code, store)
            print(f"{s.state:16} {code}: fetched {s.records_fetched} files ({s.raw_new} new), "
                  f"rows new {s.rows_new}, revised {s.rows_revised}, unchanged {s.rows_unchanged}, "
                  f"skipped {s.rows_skipped}")
            for c in s.checks:
                if c["outcome"] != "pass":
                    print(f"  DQ {c['outcome']:4} {c['check_code']}: {c['rows_failed']} of {c['rows_checked']}")
            if s.checks_not_implemented:
                print(f"  DQ rules not run yet: {', '.join(s.checks_not_implemented)}")
            if s.error:
                print(f"  {s.error}")
            ok &= s.state in ("SUCCEEDED", "PARTIAL_SUCCESS")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
