"""Command line: run one or more datasets. Draft by Claude, 2026-12-21.

  python -m mi.ingest.run --dataset WB_WDI_TRADE_VN --dataset UNCOMTRADE_PARTNER_MIRROR
  python -m mi.ingest.run --all-api            # every approved dataset whose access method is api
  python -m mi.ingest.run --dataset VN_CUSTOMS_TRADE_MONTHLY --file data/2025-T12T-5X.pdf \
      --source-url "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/2025-T12T-5X(VN-CT).pdf"
                                               # a table saved from the website; the address is what
                                               # citations point to and gives the release date
  python -m mi.ingest.run --dataset VN_NSO_SOCIOECON_MONTHLY --url https://www.nso.gov.vn/...
                                               # one older NSO report instead of the latest ones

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
    ap.add_argument("--file", action="append", default=[],
                    help="a file saved by hand, for a dataset whose connector reads files; repeat for several")
    ap.add_argument("--source-url", action="append", default=[],
                    help="where each --file was downloaded from, in the same order (optional)")
    ap.add_argument("--url", action="append", default=[],
                    help="fetch this page instead of the latest ones (NSO reports); repeat for several")
    args = ap.parse_args(argv)
    if args.source_url and len(args.source_url) != len(args.file):
        ap.error("give one --source-url for each --file, or none")
    override = {}
    if args.file:
        missing = [f for f in args.file if not os.path.isfile(f)]
        if missing:
            ap.error(f"file not found: {', '.join(missing)}")
        override = {"files": [os.path.abspath(f) for f in args.file], "source_urls": list(args.source_url)}

    if args.url:
        if args.dataset != ["VN_NSO_SOCIOECON_MONTHLY"] or args.all_api:
            ap.error("--url works with --dataset VN_NSO_SOCIOECON_MONTHLY only")
        override["urls"] = list(args.url)

    load_dotenv(".env")
    if args.store:
        os.environ["MI_RAW_STORE"] = args.store
    import psycopg

    from mi.ingest.runner import run_dataset
    from mi.ingest.storage import StoreUnavailable, store_from_env

    dsn = os.environ.get("MI_INGEST_DSN") or f"dbname={os.environ.get('MI_DB', 'mi')}"
    try:
        store = store_from_env()
    except StoreUnavailable as exc:
        print(f"DỪNG: {exc}.")
        return 1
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
            s = run_dataset(conn, code, store, config_override=override)
            print(f"{s.state:16} {code}: fetched {s.records_fetched} files ({s.raw_new} new), "
                  f"rows new {s.rows_new}, revised {s.rows_revised}, unchanged {s.rows_unchanged}, "
                  f"skipped {s.rows_skipped}")
            if s.docs_new or s.docs_unchanged:
                print(f"  documents new or changed {s.docs_new}, unchanged {s.docs_unchanged}, "
                      f"chunks {s.chunks_new} (index them with: python -m mi.docs.index)")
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
