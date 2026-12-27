"""Download the Customs trade tables from January 2024 on, exports and imports, and load them.

  python -m mi customs-tables               # download what is missing, then load it
  python -m mi customs-tables --flow M      # imports only (X: exports only)
  python -m mi customs-tables --no-load     # download only
  python -m mi customs-tables --reload      # load every file on disk again
  python -m mi customs-tables --reload 015T_2025-01.pdf    # ... or only the files named

The best table of each month is loaded: official, else revised, else preliminary. The download follows the
dataset's access policy: 10 seconds between requests and a daily limit. When the limit is reached, run it again
the next day: files already on disk and addresses already tried are skipped.
Files, their addresses and the progress are in data/customs/tables. A preliminary table that is found on none of
the usual days: save it from www.customs.gov.vn and load it with
python -m mi ingest --dataset VN_CUSTOMS_TRADE_MONTHLY --file ... --source-url ...
Exit code: 0 all tables, 1 an error, 2 daily limit reached, 3 some tables not found."""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import date

from mi.data_pipeline.application.ports.storage import StoreUnavailable
from mi.data_pipeline.application.sync_customs_tables import DATASET, RESERVED_REQUESTS, CustomsDownload, CustomsLoad
from mi.data_pipeline.domain.customs_tables import Table, TableCatalog
from mi.data_pipeline.infrastructure.postgres.connection import connect_ingest
from mi.data_pipeline.infrastructure.sources.customs import read_points
from mi.data_pipeline.infrastructure.storage.local import LocalTableFolder
from mi.entrypoints import bootstrap
from mi.entrypoints.settings import REGISTRY_DIR, Settings

ADDRESSES = REGISTRY_DIR / "customs_addresses.tsv"
STOPPED = {"limit": "Hết lượt tải hôm nay: chạy lại vào ngày mai để tải tiếp.",
           "stopped": "Việc tải bị dừng giữa chừng, xem dòng DỪNG ở trên."}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--folder", default="data/customs/tables")
    parser.add_argument("--flow", choices=["MX", "M", "X"], default="MX", help="M imports, X exports, MX both")
    parser.add_argument("--no-load", action="store_true")
    parser.add_argument("--no-download", action="store_true")
    parser.add_argument("--reload", nargs="*", metavar="FILE", help="load again: the files named, or all")


def run(args: argparse.Namespace, settings: Settings) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)      # the download is slow: show each table as it comes
    try:                                    # before any download: a table that cannot be stored is not loaded
        # With --no-load nothing is stored, so MinIO need not run.
        store = bootstrap.raw_store(replace(settings.raw_store, kind="local") if args.no_load else settings.raw_store)
    except StoreUnavailable as exc:
        print(f"DỪNG: {exc}. Chưa tải gì, không mất lượt tải trong ngày.")
        return 1
    folder = LocalTableFolder(args.folder)
    catalog = TableCatalog.from_tsv(ADDRESSES.read_text(encoding="utf-8"))
    today = date.today()
    tables = catalog.wanted(today, args.flow)
    result, ok = "done", True
    with connect_ingest(settings.ingest_dsn) as conn:
        runner = bootstrap.dataset_runner(conn, store, settings)
        dataset = runner.uow.runs.dataset(DATASET)
        approved = runner.uow.runs.can_fetch(dataset.dataset_id)
        runner.uow.commit()
        if not approved or dataset.policy is None:
            print(f"DỪNG: {DATASET} chưa được duyệt (catalog.can_fetch).")
            return 1
        if not args.no_download:
            quota = dataset.policy.daily_quota
            policy = replace(dataset.policy, daily_quota=None if quota is None else max(0, quota - RESERVED_REQUESTS))
            http = runner.http_client(policy, folder.progress["requests"].get(today.isoformat(), 0))
            result = CustomsDownload(folder, catalog, http, today).run(tables)
        loading = CustomsLoad(folder, catalog, runner, read_points)
        if not args.no_load:
            ok = loading.load(tables, args.reload)
            loading.settle(tables)
    have = {t: loading.best_name(t) for t in tables}
    _report(have, folder.progress["loaded"], args.flow)
    if result != "done":
        print(STOPPED[result])
    if not ok or result == "stopped":
        return 1
    return 2 if result == "limit" else 0 if all(have.values()) else 3


def _report(have: dict[Table, str | None], loaded: list[str], flows: str) -> None:
    for flow in flows:
        names = [name for table, name in have.items() if table.flow == flow]
        got = [n for n in names if n]
        print(f"{'Nhập khẩu' if flow == 'M' else 'Xuất khẩu'}: có {len(got)}/{len(names)} biểu tháng "
              f"({sum('chinhthuc' in n for n in got)} chính thức, {sum('dieuchinh' in n for n in got)} điều chỉnh, "
              f"còn lại sơ bộ), đã nạp {sum(n in loaded for n in got)}.")
