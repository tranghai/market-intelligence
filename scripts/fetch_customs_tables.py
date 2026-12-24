"""Download the Customs trade tables from January 2024 on, exports and imports, and load them.
Draft by Claude, 2026-12-23.

  python scripts/fetch_customs_tables.py               # download what is missing, then load it
  python scripts/fetch_customs_tables.py --flow M      # imports only (X: exports only)
  python scripts/fetch_customs_tables.py --no-load     # download only
  python scripts/fetch_customs_tables.py --reload      # load every file on disk again
  python scripts/fetch_customs_tables.py --reload 015T_2025-01.pdf    # ... or only the files named

Exports and imports go the same way. Each month has two tables a side, by commodity group for the whole
country (015.T exports, 016.T imports) and by country and group (020.T exports, 021.T imports), plus the
official ("Chính thức") table by country for December, which holds the final figures of the year.

The address of a table contains the day it was put online. The Customs list page shows it only in a
browser, so addresses read there by hand are in LISTED; for the rest the script tries the known days first, then the usual ones (weekdays only). The two sides of a
month go online together, so one found gives the address of the other. It follows the dataset's access
policy: 10 seconds between requests and a daily limit. When the limit is reached, run it again the next
day: files already on disk and addresses already tried are skipped.
Files, their addresses and the progress are in data/customs/tables.
When Customs has replaced a file, the new one is loaded as a revision and the old one kept as ..._cu.pdf.
A table that is found on none of the usual days: look up its address on the list page and add it to LISTED.
Exit code: 0 all tables, 1 an error, 2 daily limit reached, 3 some tables not found.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mi.env import load_dotenv  # noqa: E402
from mi.ingest.http import FetchFailed, PoliteFetcher, PolicyBlocked  # noqa: E402

DATASET = "VN_CUSTOMS_TRADE_MONTHLY"
BASE = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC"
FIRST = (2024, 1)
GROUP_FORMS = {"M": "016.T", "X": "015.T"}
COUNTRY_FORMS = {"M": "021.T", "X": "020.T"}
CODES = {"016.T": "2n", "015.T": "2x", "021.T": "5n", "020.T": "5x"}      # as in the file name
RESERVE = 5          # requests of the daily limit left for other loads

# Days seen in addresses or on the Customs list page (searched on 2026-12-23), for both sides. The month is
# the one after the table's month.
KNOWN_DAY = {
    "2": {(2024, 2): 11, (2024, 3): 9, (2024, 12): 10, (2025, 7): 6, (2025, 10): 6, (2025, 11): 8, (2025, 12): 7,
          (2026, 1): 6, (2026, 3): 7, (2026, 5): 4, (2026, 6): 6, (2026, 8): 7, (2026, 11): 4},
    "5": {(2024, 12): 10, (2025, 1): 6, (2026, 1): 10, (2026, 3): 10, (2026, 4): 11, (2026, 5): 10,
          (2026, 7): 10, (2026, 8): 10},
}
USUAL_DAYS = {"2": [6, 7, 5, 8, 9, 10, 4, 11, 12, 13], "5": [10, 11, 9, 12, 8, 13, 14, 15, 7, 6, 16, 17, 18]}
# Official year tables: these days are known for exports; the import table is expected on the same day.
OFFICIAL = {(2024, 12): date(2025, 5, 13), (2025, 12): date(2026, 5, 18)}
# Addresses read on the Customs list page (customs.gov.vn, pageId=5002) on 25 December 2026, for the tables whose
# address the pattern does not give, or whose first file Customs has since replaced with another one. A table already
# downloaded from an older address is downloaded again from here and loaded as a revision.
LISTED = {
    "016T_2024-01.pdf": "2024/2/21/5232024-T1-2N(VN-SB).pdf",
    "015T_2024-01.pdf": "2024/2/21/1632024-T1-2X(VN-SB).pdf",
    "021T_2024-01.pdf": "2024/5/10/2024-T1-5N(VN-SB)new.pdf",
    "020T_2024-01.pdf": "2024/5/10/2024-T1-5X(VN-SB)new.pdf",
    "021T_2024-02.pdf": "2024/5/10/2024-t2-5n(vn-sb)new.pdf",
    "020T_2024-02.pdf": "2024/5/10/2024-t2-5x(vn-sb)%20new.pdf",
    "021T_2024-03.pdf": "2024/5/10/2024-t3-5n(vn-sb)NEW.pdf",
    "020T_2024-03.pdf": "2024/5/10/9962024-T3-5X(VN-SB)new.pdf",
    "021T_2024-04.pdf": "2024/5/10/2024-T4-5N(VN-SB)%20new.pdf",
    "020T_2024-04.pdf": "2024/5/10/2024-T4-5X(VN-SB)%20new.pdf",
    "016T_2024-05.pdf": "2024/6/10/2024-t5-2n(vn-sb).pdf",
    "015T_2024-05.pdf": "2024/6/10/2024-t5-2x(vn-sb).pdf",
    "021T_2024-05.pdf": "2024/6/10/2024-t5-5n(vn-sb).pdf",      # not seen on the page; the other three moved there
    "020T_2024-05.pdf": "2024/6/10/2024-t5-5x(vn-sb).pdf",
    "016T_2024-08.pdf": "2024/9/11/2024-t08-2n(vn-sb).pdf",
    "015T_2024-08.pdf": "2024/9/11/2024-t08-2x(vn-sb).pdf",
    "021T_2024-08.pdf": "2024/9/11/2024-t08-5n(vn-sb).pdf",
    "020T_2024-08.pdf": "2024/9/11/2024-t08-5x(vn-sb).pdf",
    "015T_2025-01.pdf": "2026/5/18/2025-t1-2x(vn-sb).pdf",
    "021T_2025-12.pdf": "2026/3/9/2025-t12-5n(vn-sb).pdf",
    "015T_2026-01.pdf": "2026/2/6/2026-T1-2X(VN-SB).pdf",
    "015T_2026-02.pdf": "2026/5/8/2026-t2-2x(vn-sb).pdf",
    "016T_2026-03.pdf": "2026/4/9/2026-T3-2N(VN-SB)-1.pdf",
    "015T_2026-03.pdf": "2026/5/8/2026-T3-2X(VN-SB)-1.pdf",
}
# Year ends hold the year totals, so they come first; February 2025 is used by the import golden set.
FIRST_WANTED = [(2025, 12), (2024, 12), (2025, 2)]

Table = tuple[str, tuple[int, int], bool]      # form, (year, month), official


def months(today: date) -> list[tuple[int, int]]:
    """January 2024 to last month."""
    out, (y, m) = [], FIRST
    while (y, m) < (today.year, today.month):
        out.append((y, m))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def wanted(today: date, flows: str = "MX") -> list[Table]:
    """Imports first (exports by group are already loaded), and in each side the most used tables first."""
    ms = months(today)
    first = [ym for ym in FIRST_WANTED if ym in ms]
    order = first + [ym for ym in reversed(ms) if ym not in first]
    out: list[Table] = []
    for flow in flows:
        out += [(COUNTRY_FORMS[flow], ym, True) for ym in OFFICIAL]
        out += [(form[flow], ym, False) for ym in order for form in (GROUP_FORMS, COUNTRY_FORMS)]
    return out


def file_name(form: str, ym: tuple[int, int], official: bool) -> str:
    return f"{form.replace('.', '')}_{ym[0]}-{ym[1]:02d}{'_chinhthuc' if official else ''}.pdf"


def listed(name: str) -> str | None:
    return f"{BASE}/{LISTED[name]}" if name in LISTED else None


def old_name(name: str) -> str:
    """Where the file that Customs replaced is kept."""
    return name.replace(".pdf", "_cu.pdf")


def day_of(url: str) -> date:
    y, m, d = (int(x) for x in url.split("/")[-4:-1])
    return date(y, m, d)


def other_side(url: str) -> str:
    """The address of the export table for an import table's address, and the other way round."""
    return re.sub(r"-([25])([nNxX])\(", lambda m: f"-{m[1]}{m[2].translate(str.maketrans('nNxX', 'xXnN'))}(", url)


def twin_name(form: str, ym: tuple[int, int], official: bool) -> str:
    """File name of the same table of the other side: 016.T for 015.T, 020.T for 021.T, and so on."""
    pairs = {a: b for f in (GROUP_FORMS, COUNTRY_FORMS) for a, b in ((f["M"], f["X"]), (f["X"], f["M"]))}
    return file_name(pairs[form], ym, official)


def candidates(form: str, ym: tuple[int, int], official: bool, found: dict[str, str],
               missing: frozenset[str] | set[str] = frozenset()) -> Iterator[str]:
    """Addresses to try, most likely first. found: file name -> address of the tables already found.
    missing: addresses that do not exist. All 56 export tables found by 24 December 2026 were at the address
    of their import table, so an address that failed for one side is not tried for the other, except on the
    day the month's other table came out."""
    code = CODES[form]
    kind = code[0]
    side = "M" if code[1] == "n" else "X"
    twin = found.get(twin_name(form, ym, official))
    first = other_side(twin) if twin else None
    if first:
        yield first
    y, m = ym
    if official:
        d = OFFICIAL[ym]
        url = f"{BASE}/{d.year}/{d.month}/{d.day}/{y}-T{m}T-{code.upper()}(VN-CT).pdf"
        if url != first:
            yield url
        return
    py, pm = (y, m + 1) if m < 12 else (y + 1, 1)
    days = [d for d in USUAL_DAYS[kind] if date(py, pm, d).weekday() < 5]
    # The table by country never comes before the one without countries. Until December 2025 the two came
    # on the same day; since January 2026 it follows three to six days later.
    mate = found.get(file_name((GROUP_FORMS if kind == "5" else COUNTRY_FORMS)[side], ym, False))
    d0 = day_of(mate).day if mate else None
    if d0:
        if kind == "5":
            near = [d for d in range(d0, d0 + 3) if date(py, pm, d).weekday() < 5]
            later = [d for d in days if d >= d0]
            days = list(dict.fromkeys(near[:1] + later + near if y < 2026 else later + near))
        else:
            days = [d for d in days if d <= d0] or days
    # Both spellings occur, and the server tells them apart.
    names = (f"{y}-t{m}-{code}(vn-sb).pdf", f"{y}-T{m}-{code.upper()}(VN-SB).pdf")
    mixed = (f"{y}-T{m}-{code.upper()}(vn-sb).pdf", f"{y}-t{m}-{code}(VN-SB).pdf",
             f"{y}-T{m}-{code}(vn-sb).pdf", f"{y}-t{m}-{code.upper()}(VN-SB).pdf")
    if m < 10:      # August 2024 is written t08
        names += (f"{y}-t{m:02d}-{code}(vn-sb).pdf",)
    known = KNOWN_DAY[kind].get(ym)
    urls = [f"{BASE}/{py}/{pm}/{known}/{name}" for name in names] if known else []
    urls += [f"{BASE}/{py}/{pm}/{d}/{name}" for name in names for d in days if d != known]
    urls += [f"{BASE}/{py}/{pm}/{d0}/{name}" for name in mixed if d0]
    rest = [d for d in range(1, 26) if d not in days and d != known and date(py, pm, d).weekday() < 5]
    rest.sort(key=lambda d: (d < min(days), abs(d - max(days))))        # late first, then early
    urls += [f"{BASE}/{py}/{pm}/{d}/{name}" for d in rest for name in names]
    yield from (u for u in urls if u != first and (other_side(u) not in missing or day_of(u).day == d0))


class State:
    def __init__(self, folder: Path):
        self.path = folder / "progress.json"
        self.data: dict[str, Any] = {"requests": {}, "missing": [], "urls": {}, "loaded": []}
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


def download(folder: Path, state: State, http: PoliteFetcher, tables: list[Table], today: date,
             log: Any = print) -> str:
    """Fetch missing tables. Returns 'done', 'limit' or 'stopped'."""
    refused = 0

    def replaced(name: str) -> bool:
        """Downloaded before, but from an address the Customs page no longer links to."""
        url = listed(name)
        return (url is not None and (folder / name).exists() and state.data["urls"].get(name) != url
                and url not in state.data["missing"])

    pending = [t for t in tables if not (folder / file_name(*t)).exists() or replaced(file_name(*t))]
    while pending:
        # A table whose other side is found costs one request, so these go first.
        form, ym, official = pending.pop(next((i for i, t in enumerate(pending) if twin_name(*t) in state.data["urls"]), 0))
        name = file_name(form, ym, official)
        early, again, exact = False, replaced(name), listed(name)
        urls = [] if again else candidates(form, ym, official, state.data["urls"], set(state.data["missing"]))
        for url in itertools.chain([exact] if exact else [], (u for u in urls if u != exact)):
            if day_of(url) > today:
                early = True
                continue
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
                state.data["requests"][today.isoformat()] = http.used_today
            refused = 0
            if resp is not None and resp.body[:4] == b"%PDF":
                if again:
                    (folder / name).replace(folder / old_name(name))
                    state.data["loaded"] = [n for n in state.data["loaded"] if n != name]
                (folder / name).write_bytes(resp.body)
                state.data["urls"][name] = url
                state.save()
                log(f"{'THAY ' if again else 'OK   '}  {name}  {len(resp.body) / 1e6:.1f} MB  {url}")
                break
            if day_of(url) < today:             # today's table may still come
                state.data["missing"].append(url)
        else:
            log(f"GIỮ BẢN CŨ  {name}: địa chỉ mới không có biểu" if again
                else f"CHƯA ĐĂNG  {name}" if early else f"THIẾU  {name}: không thấy ở các ngày thường đăng")
        state.save()
    return "done"


def load(folder: Path, state: State, conn: Any, store: Any, tables: list[Table], again: list[str] | None = None, log: Any = print) -> bool:
    """again: file names to load even if they were loaded before; an empty list means all."""
    from mi.ingest.runner import run_dataset
    # Oldest address first, so that a later table revises an earlier one and not the other way round.
    names = sorted((n for n in (file_name(*t) for t in tables) if n in state.data["urls"] and (folder / n).exists()),
                   key=lambda n: (day_of(state.data["urls"][n]), n))
    ok = True
    for name in names:
        if name in state.data["loaded"] and (again is None or (again and name not in again)):
            continue
        s = run_dataset(conn, DATASET, store, config_override={
            "files": [str(folder / name)], "source_urls": [state.data["urls"][name]]})
        good = s.state in ("SUCCEEDED", "PARTIAL_SUCCESS") and s.records_fetched == 1
        log(f"{s.state:16} {name}: rows new {s.rows_new}, revised {s.rows_revised}, unchanged {s.rows_unchanged}, "
            f"skipped {s.rows_skipped}")
        for c in s.checks:
            if c["outcome"] != "pass":
                log(f"  DQ {c['outcome']} {c['check_code']}: {json.dumps(c['detail'], ensure_ascii=False, default=str)[:600]}")
        if good and (folder / old_name(name)).exists():
            log(f"  so với bản cũ: {compare(folder / old_name(name), folder / name)}")
        if s.rows_skipped:
            log(f"  bỏ qua: {skipped_note(folder / name)}")
        if s.error:
            log(f"  {s.error}")
        ok &= good
        if good and name not in state.data["loaded"]:
            state.data["loaded"].append(name)
            state.save()
    return ok


def compare(old: Path, new: Path) -> str:
    """What changed between the file that Customs replaced and the new one. A row that only the old file has
    stays in the database, so it is named here."""
    from mi.connectors import customs

    def values(path: Path) -> dict[tuple[Any, ...], Any]:
        points, _ = customs.to_points(customs.parse_tables(customs.pdf_words(path.read_bytes())))
        return {(p.partner[1], p.commodity[1], p.period_start, p.frequency, json.dumps(p.dimensions, sort_keys=True)):
                p.value_usd for p in points}
    a, b = values(old), values(new)
    changed = [k for k in a.keys() & b.keys() if a[k] != b[k]]
    gone = sorted(a.keys() - b.keys(), key=str)
    text = f"{len(changed)} số đổi, {len(b.keys() - a.keys())} dòng mới, {len(gone)} dòng chỉ có ở bản cũ"
    if changed:
        k = max(changed, key=lambda k: abs(b[k] - a[k]))
        text += f"; đổi nhiều nhất {k[0]} {k[1]} {k[4]}: {a[k]:,.0f} -> {b[k]:,.0f}"
    return text + (f"; bản cũ: {', '.join(f'{k[0]} {k[1]} {k[4]}' for k in gone[:10])}" if gone else "")


def skipped_note(path: Path) -> str:
    """What the connector could not use in a file, for the log."""
    from mi.connectors import customs
    _, skipped = customs.to_points(customs.parse_tables(customs.pdf_words(path.read_bytes())))
    seen = {json.dumps({k: v for k, v in s.items() if k != "page"}, ensure_ascii=False, sort_keys=True) for s in skipped}
    return "; ".join(sorted(seen))[:900] or "không rõ, xem ingest.ingestion_runs"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", default="data/customs/tables")
    ap.add_argument("--flow", choices=["MX", "M", "X"], default="MX", help="M imports, X exports, MX both")
    ap.add_argument("--no-load", action="store_true")
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--reload", nargs="*", metavar="FILE", help="load again: the files named, or all")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    load_dotenv(".env")
    import psycopg

    from mi.connectors.contract import AccessPolicy
    from mi.ingest.storage import StoreUnavailable, store_from_env
    try:                                    # before any download: a table that cannot be stored is not loaded
        store = None if args.no_load else store_from_env()
    except StoreUnavailable as exc:
        print(f"DỪNG: {exc}. Chưa tải gì, không mất lượt tải trong ngày.")
        return 1
    folder = Path(args.folder)
    folder.mkdir(parents=True, exist_ok=True)
    state = State(folder)
    today = date.today()
    tables = wanted(today, args.flow)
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
            http = PoliteFetcher(policy, used_today=state.data["requests"].get(today.isoformat(), 0))
            result = download(folder, state, http, tables, today)
        ok = args.no_load or load(folder, state, conn, store, tables, args.reload)
    for flow in args.flow:
        names = [file_name(*t) for t in wanted(today, flow)]
        print(f"{'Nhập khẩu' if flow == 'M' else 'Xuất khẩu'}: có {sum((folder / n).exists() for n in names)}/{len(names)} biểu, "
              f"đã nạp {sum(n in state.data['loaded'] for n in names)}.")
    if result != "done":
        print({"limit": "Hết lượt tải hôm nay: chạy lại vào ngày mai để tải tiếp.",
               "stopped": "Việc tải bị dừng giữa chừng, xem dòng DỪNG ở trên."}[result])
    if not ok or result == "stopped":
        return 1
    return 2 if result == "limit" else 0 if all((folder / file_name(*t)).exists() for t in tables) else 3


if __name__ == "__main__":
    sys.exit(main())
