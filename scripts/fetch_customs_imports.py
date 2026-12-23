"""Download the Customs import tables, January 2024 to November 2026, and load them. Draft by Claude, 2026-12-23.

  python scripts/fetch_customs_imports.py              # download what is missing, then load it
  python scripts/fetch_customs_imports.py --no-load    # download only
  python scripts/fetch_customs_imports.py --reload     # load every file on disk again

Two tables a month: 016.T (by commodity group, whole country) and 021.T (by country and group), plus the
official ("Chính thức") 021.T for December 2024 and 2025, which holds the final figures of the year.

The address of a table contains the day it was put online, which is not listed anywhere a program can
read, so the script tries the known days first, then the usual ones (weekdays only). It follows the
dataset's access policy: 10 seconds between requests and a daily limit. When the limit is reached, run
it again the next day: files already on disk and addresses already tried are skipped.
Files, their addresses and the progress are in data/customs/import.
A table that is found on none of the usual days: save it from www.customs.gov.vn and load it with
python -m mi.ingest.run --dataset VN_CUSTOMS_TRADE_MONTHLY --file ... --source-url ...
Exit code: 0 all tables, 1 an error, 2 daily limit reached, 3 some tables not found.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mi.env import load_dotenv  # noqa: E402
from mi.ingest.http import FetchFailed, PoliteFetcher, PolicyBlocked  # noqa: E402

DATASET = "VN_CUSTOMS_TRADE_MONTHLY"
BASE = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC"
FIRST, LAST = (2024, 1), (2026, 11)
FORMS = {"016.T": "2n", "021.T": "5n"}
RESERVE = 5          # requests of the daily limit left for other loads

# Days seen in addresses or on the Customs list page (searched on 2026-12-23). The month is the one after
# the table's month. 015.T, the export table, goes online together with 016.T, and 020.T with 021.T.
KNOWN_DAY = {
    "016.T": {(2024, 2): 11, (2024, 3): 9, (2024, 12): 10, (2025, 7): 6, (2025, 10): 6, (2025, 11): 8, (2025, 12): 7,
              (2026, 1): 6, (2026, 3): 7, (2026, 5): 4, (2026, 6): 6, (2026, 8): 7, (2026, 11): 4},
    "021.T": {(2024, 12): 10, (2025, 1): 6, (2026, 1): 10, (2026, 3): 10, (2026, 4): 11, (2026, 5): 10,
              (2026, 7): 10, (2026, 8): 10},
}
USUAL_DAYS = {"016.T": [6, 7, 5, 8, 9, 10, 4, 11, 12, 13], "021.T": [10, 11, 9, 12, 8, 13, 14, 15, 7, 6, 16, 17, 18]}
# Official year tables: seen for exports (020.T); the import table is expected on the same day.
OFFICIAL = {(2024, 12): (date(2025, 5, 13), "2024-T12T-5N(VN-CT).pdf"),
            (2025, 12): (date(2026, 5, 18), "2025-T12T-5N(VN-CT).pdf")}


def months() -> list[tuple[int, int]]:
    out, (y, m) = [], FIRST
    while (y, m) <= LAST:
        out.append((y, m))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def wanted() -> list[tuple[str, tuple[int, int], bool]]:
    """(form, month, official), the year ends and the newest month first: they hold the year totals."""
    first = [(2025, 12), (2024, 12), (2026, 11), (2025, 11)]
    order = first + [ym for ym in reversed(months()) if ym not in first]
    out = [("021.T", ym, True) for ym in OFFICIAL]
    return out + [(form, ym, False) for ym in order for form in FORMS]


def file_name(form: str, ym: tuple[int, int], official: bool) -> str:
    return f"{form.replace('.', '')}_{ym[0]}-{ym[1]:02d}{'_chinhthuc' if official else ''}.pdf"


def candidates(form: str, ym: tuple[int, int], official: bool, other_day: int | None = None) -> Iterator[str]:
    """Addresses to try, most likely first. other_day: the day the month's other table was found."""
    y, m = ym
    if official:
        day, name = OFFICIAL[ym]
        yield f"{BASE}/{day.year}/{day.month}/{day.day}/{name}"
        return
    py, pm = (y, m + 1) if m < 12 else (y + 1, 1)
    days = [d for d in USUAL_DAYS[form] if date(py, pm, d).weekday() < 5]
    if form == "021.T" and other_day:           # never before the table without countries
        days = [d for d in days if d >= other_day] or days
    if form == "016.T" and other_day:
        days = [d for d in days if d <= other_day] or days
    code = FORMS[form]
    names = (f"{y}-t{m}-{code}(vn-sb).pdf", f"{y}-T{m}-{code.upper()}(VN-SB).pdf")   # both spellings occur
    known = KNOWN_DAY[form].get(ym)
    if known:
        for name in names:
            yield f"{BASE}/{py}/{pm}/{known}/{name}"
    for name in names:
        for d in days:
            if d != known:
                yield f"{BASE}/{py}/{pm}/{d}/{name}"


class State:
    def __init__(self, folder: Path):
        self.path = folder / "progress.json"
        self.data: dict[str, Any] = {"requests": {}, "missing": [], "urls": {}, "loaded": []}
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


def download(folder: Path, state: State, http: PoliteFetcher, log: Any = print) -> str:
    """Fetch missing tables. Returns 'done', 'limit' or 'stopped'."""
    today = date.today().isoformat()
    refused = 0
    for form, ym, official in wanted():
        name = file_name(form, ym, official)
        if (folder / name).exists():
            continue
        other = None
        if not official:
            twin = state.data["urls"].get(file_name("021.T" if form == "016.T" else "016.T", ym, False))
            other = int(twin.rsplit("/", 2)[1]) if twin else None
        for url in candidates(form, ym, official, other):
            if url in state.data["missing"]:
                continue
            try:
                resp = http.get(url, {"Accept": "application/pdf"})
            except PolicyBlocked as exc:
                state.save()
                log(f"DỪNG: {exc}")
                return "limit" if "quota" in str(exc) else "stopped"
            except FetchFailed as exc:
                refused = refused + 1 if exc.status in (401, 403) else 0
                if exc.status in (400, 404, 410):
                    resp = None
                elif refused in (1, 2):         # maybe this address only; it is not marked as missing
                    continue
                else:
                    state.save()
                    log(f"DỪNG: trang Hải quan không trả biểu ({exc})")
                    return "stopped"
            finally:
                state.data["requests"][today] = http.used_today
            refused = 0
            if resp is not None and resp.body[:4] == b"%PDF":
                (folder / name).write_bytes(resp.body)
                state.data["urls"][name] = url
                state.save()
                log(f"OK     {name}  {len(resp.body) / 1e6:.1f} MB  {url}")
                break
            state.data["missing"].append(url)
        else:
            log(f"THIẾU  {name}: không thấy ở các ngày thường đăng")
        state.save()
    return "done"


def load(folder: Path, state: State, conn: Any, store: Any, again: bool = False, log: Any = print) -> bool:
    from mi.ingest.runner import run_dataset
    # Oldest address first, so that a later table revises an earlier one and not the other way round.
    names = sorted((n for n in state.data["urls"] if (folder / n).exists()),
                   key=lambda n: ([int(x) for x in state.data["urls"][n].split("/")[-4:-1]], n))
    ok = True
    for name in names:
        if name in state.data["loaded"] and not again:
            continue
        s = run_dataset(conn, DATASET, store, config_override={
            "files": [str(folder / name)], "source_urls": [state.data["urls"][name]]})
        good = s.state in ("SUCCEEDED", "PARTIAL_SUCCESS") and s.records_fetched == 1
        log(f"{s.state:16} {name}: rows new {s.rows_new}, revised {s.rows_revised}, unchanged {s.rows_unchanged}, "
            f"skipped {s.rows_skipped}")
        for c in s.checks:
            if c["outcome"] != "pass":
                log(f"  DQ {c['outcome']} {c['check_code']}: {json.dumps(c['detail'], ensure_ascii=False, default=str)[:600]}")
        if s.rows_skipped:
            log(f"  bỏ qua: {skipped_note(folder / name)}")
        if s.error:
            log(f"  {s.error}")
        ok &= good
        if good and name not in state.data["loaded"]:
            state.data["loaded"].append(name)
            state.save()
    return ok


def skipped_note(path: Path) -> str:
    """What the connector could not use in a file, for the log."""
    from mi.connectors import customs
    _, skipped = customs.to_points(customs.parse_tables(customs.pdf_words(path.read_bytes())))
    seen = {json.dumps({k: v for k, v in s.items() if k != "page"}, ensure_ascii=False, sort_keys=True) for s in skipped}
    return "; ".join(sorted(seen))[:900] or "không rõ, xem ingest.ingestion_runs"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", default="data/customs/import")
    ap.add_argument("--no-load", action="store_true")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--reload", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    load_dotenv(".env")
    import psycopg

    from mi.connectors.contract import AccessPolicy
    from mi.ingest.storage import store_from_env
    folder = Path(args.folder)
    folder.mkdir(parents=True, exist_ok=True)
    state = State(folder)
    dsn = os.environ.get("MI_INGEST_DSN") or f"dbname={os.environ.get('MI_DB', 'mi')}"
    with psycopg.connect(dsn) as conn:
        row = conn.execute("""SELECT p.allow_domains, p.respect_robots, p.min_interval_s, p.daily_quota, p.user_agent,
                                     p.max_bytes, catalog.can_fetch(d.dataset_id)
                              FROM catalog.source_datasets d JOIN catalog.access_policies p USING (dataset_id)
                              WHERE d.dataset_code = %s""", (DATASET,)).fetchone()
        conn.commit()
        if row is None or not row[6]:
            print(f"DỪNG: {DATASET} chưa được duyệt (catalog.can_fetch).")
            return 1
        result = "done"
        if not args.no_download:
            quota = max(0, row[3] - RESERVE) if row[3] is not None else None
            policy = AccessPolicy(allow_domains=tuple(row[0]), respect_robots=row[1], min_interval_s=float(row[2]),
                                  daily_quota=quota, user_agent=row[4], max_bytes=int(row[5]))
            http = PoliteFetcher(policy, used_today=state.data["requests"].get(date.today().isoformat(), 0))
            result = download(folder, state, http)
        ok = args.no_load or load(folder, state, conn, store_from_env(), args.reload)
    have = sum((folder / file_name(*w)).exists() for w in wanted())
    note = {"limit": " Hết lượt tải hôm nay: chạy lại vào ngày mai để tải tiếp.",
            "stopped": " Việc tải bị dừng giữa chừng, xem dòng DỪNG ở trên."}
    print(f"Đã có {have}/{len(wanted())} biểu, đã nạp {len(state.data['loaded'])}.{note.get(result, '')}")
    return 1 if not ok or result == "stopped" else 2 if result == "limit" else 0 if have == len(wanted()) else 3


if __name__ == "__main__":
    sys.exit(main())
