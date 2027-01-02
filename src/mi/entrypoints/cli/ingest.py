"""Run one or more datasets.

  python -m mi ingest --dataset WB_WDI_TRADE_VN --dataset UNCOMTRADE_PARTNER_MIRROR
  python -m mi ingest --all-api                # every approved dataset whose access method is api
  python -m mi ingest --dataset VN_CUSTOMS_TRADE_MONTHLY --file data/2025-T12T-5X.pdf \\
      --source-url "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/2025-T12T-5X(VN-CT).pdf"
                                               # a table saved from the website; the address is what
                                               # citations point to and gives the release date
  python -m mi ingest --dataset VN_NSO_SOCIOECON_MONTHLY --url https://www.nso.gov.vn/...
                                               # one older NSO report instead of the latest ones

Reads .env from the current folder: MI_INGEST_DSN for the database (else the usual PG* variables with dbname
MI_DB), MI_RAW_STORE=minio (default) or local for the original files.
Exit code 0 when every run SUCCEEDED or PARTIAL_SUCCESS, 1 otherwise."""
from __future__ import annotations

import argparse
import os
from dataclasses import replace
from typing import Any

from mi.data_pipeline.application.ports.storage import StoreUnavailable
from mi.data_pipeline.domain.ingestion import RunSummary
from mi.data_pipeline.infrastructure.postgres.connection import connect_ingest
from mi.entrypoints import bootstrap
from mi.entrypoints.settings import PAGE_TEXTS_FILE, Settings
from mi.entrypoints.yaml_files import read_yaml


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dataset", action="append", default=[], help="dataset_code; repeat for several")
    parser.add_argument("--all-api", action="store_true", help="every approved dataset with access_method api")
    parser.add_argument("--store", choices=["minio", "local"], help="override MI_RAW_STORE")
    parser.add_argument("--file", action="append", default=[],
                        help="a file saved by hand, for a dataset whose connector reads files; repeat for several")
    parser.add_argument("--source-url", action="append", default=[],
                        help="where each --file was downloaded from, in the same order (optional)")
    parser.add_argument("--url", action="append", default=[],
                        help="fetch this page instead of the latest ones (NSO reports); repeat for several")
    parser.set_defaults(error=parser.error)


def _override(args: argparse.Namespace) -> dict[str, Any]:
    """What the command line changes in the connector's config, for this run only."""
    if args.source_url and len(args.source_url) != len(args.file):
        args.error("give one --source-url for each --file, or none")
    override: dict[str, Any] = {}
    if args.file:
        missing = [f for f in args.file if not os.path.isfile(f)]
        if missing:
            args.error(f"file not found: {', '.join(missing)}")
        override |= {"files": [os.path.abspath(f) for f in args.file], "source_urls": list(args.source_url),
                     "page_texts": read_yaml(PAGE_TEXTS_FILE)["pages"]}
    if args.url:
        if args.dataset != ["VN_NSO_SOCIOECON_MONTHLY"] or args.all_api:
            args.error("--url works with --dataset VN_NSO_SOCIOECON_MONTHLY only")
        override["urls"] = list(args.url)
    return override


def run(args: argparse.Namespace, settings: Settings) -> int:
    override = _override(args)
    store_settings = replace(settings.raw_store, kind=args.store) if args.store else settings.raw_store
    try:
        store = bootstrap.raw_store(store_settings)
    except StoreUnavailable as exc:
        print(f"DỪNG: {exc}.")
        return 1
    with connect_ingest(settings.ingest_dsn) as conn:
        runner = bootstrap.dataset_runner(conn, store, settings)
        codes = list(args.dataset)
        if args.all_api:
            codes += runner.uow.runs.approved_api_datasets()
            runner.uow.commit()
        if not codes:
            args.error("give --dataset or --all-api")
        ok = True
        for code in dict.fromkeys(codes):
            summary = runner.run(code, config_override=override)
            print_summary(summary)
            ok &= summary.ok
    return 0 if ok else 1


def print_summary(s: RunSummary) -> None:
    print(f"{s.state:16} {s.dataset_code}: fetched {s.records_fetched} files ({s.raw_new} new), "
          f"rows new {s.rows_new}, revised {s.rows_revised}, unchanged {s.rows_unchanged}, skipped {s.rows_skipped}")
    if s.rows_retired:
        print(f"  {s.rows_retired} rows are no longer in the file: kept as history, not used in answers")
    if s.docs_new or s.docs_unchanged:
        print(f"  documents new or changed {s.docs_new}, unchanged {s.docs_unchanged}, "
              f"chunks {s.chunks_new} (index them with: python -m mi index)")
    for c in s.checks:
        if c["outcome"] != "pass":
            print(f"  DQ {c['outcome']:4} {c['check_code']}: {c['rows_failed']} of {c['rows_checked']}")
    if s.checks_not_implemented:
        print(f"  DQ rules not run yet: {', '.join(s.checks_not_implemented)}")
    if s.error:
        print(f"  {s.error}")
