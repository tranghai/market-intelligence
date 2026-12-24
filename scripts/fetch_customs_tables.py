"""Download the Customs trade tables from January 2024 on, exports and imports, and load them.
Draft by Claude, 2026-12-23.

  python scripts/fetch_customs_tables.py               # download what is missing, then load it
  python scripts/fetch_customs_tables.py --flow M      # imports only (X: exports only)
  python scripts/fetch_customs_tables.py --no-load     # download only
  python scripts/fetch_customs_tables.py --reload      # load every file on disk again
  python scripts/fetch_customs_tables.py --reload 015T_2025-01.pdf    # ... or only the files named

Exports and imports go the same way. Each month has two tables a side, by commodity group for the whole
country (015.T exports, 016.T imports) and by country and group (020.T exports, 021.T imports).
Customs first puts a preliminary table online; in September it replaces January to June with a revised one
("Điều chỉnh"), and in April or May of the next year every month with the official one ("Chính thức").
The best table of each month is loaded: official, else revised, else preliminary.

The address of a table contains the day it was put online. Official and revised tables: their addresses are in
customs_addresses.tsv, read by hand on the Customs list page. Preliminary tables: the script tries the
known days first, then the usual ones (weekdays only). The two sides of a
month go online together, so one found gives the address of the other. It follows the dataset's access
policy: 10 seconds between requests and a daily limit. When the limit is reached, run it again the next
day: files already on disk and addresses already tried are skipped.
Files, their addresses and the progress are in data/customs/tables.
A preliminary table that is found on none of the usual days: save it from www.customs.gov.vn and load it with
python -m mi.ingest.run --dataset VN_CUSTOMS_TRADE_MONTHLY --file ... --source-url ...
Exit code: 0 all tables, 1 an error, 2 daily limit reached, 3 some tables not found.
"""
from __future__ import annotations

import argparse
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
# August and April 2024 have no preliminary table by country on disk. Year ends hold the year totals; February
# 2025 is used by the import golden set.
FIRST_WANTED = [(2024, 8), (2024, 4), (2025, 12), (2024, 12), (2025, 2)]


def read_addresses(path: Path) -> dict[tuple[str, tuple[int, int]], tuple[str, str]]:
    """(form, (year, month)) -> (status, address) of the official and revised tables."""
    rows = [ln.split("\t") for ln in path.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    return {(f, (int(m[:4]), int(m[5:7]))): (status, f"{BASE}/{p}") for f, m, status, _, p in rows[1:]}


FINAL = read_addresses(Path(__file__).with_name("customs_addresses.tsv"))

Table = tuple[str, tuple[int, int], bool]      # form, (year, month), official or revised


def months(today: date) -> list[tuple[int, int]]:
    """January 2024 to last month."""
    out, (y, m) = [], FIRST
    while (y, m) < (today.year, today.month):
        out.append((y, m))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def wanted(today: date, flows: str = "MX") -> list[Table]:
    """The best table of each month and form, imports first, and in each side the most used tables first."""
    ms = months(today)
    first = [ym for ym in FIRST_WANTED if ym in ms]
    order = first + [ym for ym in reversed(ms) if ym not in first]
    out: list[Table] = []
    for flow in flows:
        out += [(form[flow], ym, (form[flow], ym) in FINAL) for ym in order for form in (GROUP_FORMS, COUNTRY_FORMS)]
    return out


def file_name(form: str, ym: tuple[int, int], official: bool) -> str:
    suffix = "_" + FINAL[form, ym][0] if official else ""
    return f"{form.replace('.', '')}_{ym[0]}-{ym[1]:02d}{suffix}.pdf"


def day_of(url: str) -> date:
    y, m, d = (int(x) for x in url.split("/")[-4:-1])
    return date(y, m, d)


def other_side(url: str) -> str:
    """The address of the export table for an import table's address, and the other way round."""
    return re.sub(r"-([25])([nNxX])\(", lambda m: f"-{m[1]}{m[2].translate(str.maketrans('nNxX', 'xXnN'))}(", url)


def twin_name(form: str, ym: tuple[int, int], official: bool) -> str:
    """File name of the same table of the other side: 016.T for 015.T, 020.T for 021.T, and so on."""
    if official and (form, ym) not in FINAL:
        return ""
    pairs = {a: b for f in (GROUP_FORMS, COUNTRY_FORMS) for a, b in ((f["M"], f["X"]), (f["X"], f["M"]))}
    return file_name(pairs[form], ym, official)


def candidates(form: str, ym: tuple[int, int], official: bool, found: dict[str, str],
               missing: frozenset[str] | set[str] = frozenset()) -> Iterator[str]:
    """Addresses to try, most likely first. found: file name -> address of the tables already found.
    missing: addresses that do not exist. All 56 export tables found by 24 December 2026 were at the address
    of their import table, so an address that failed for one side is not tried for the other, except on the
    day the month's other table came out."""
    if official:
        yield FINAL[form, ym][1]
        return
    code = CODES[form]
    kind = code[0]
    side = "M" if code[1] == "n" else "X"
    twin = found.get(twin_name(form, ym, official))
    first = other_side(twin) if twin else None
    if first:
        yield first
    y, m = ym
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
    pending = [t for t in tables if not (folder / file_name(*t)).exists()]
    while pending:
        # A table whose other side is found costs one request, so these go first.
        form, ym, official = pending.pop(next((i for i, t in enumerate(pending) if twin_name(*t) in state.data["urls"]), 0))
        name = file_name(form, ym, official)
        early = False
        for url in candidates(form, ym, official, state.data["urls"], set(state.data["missing"])):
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
                (folder / name).write_bytes(resp.body)
                state.data["urls"][name] = url
                state.save()
                log(f"OK     {name}  {len(resp.body) / 1e6:.1f} MB  {url}")
                break
            if day_of(url) < today:             # today's table may still come
                state.data["missing"].append(url)
        else:
            if official and not early:
                if (folder / file_name(form, ym, False)).exists():
                    log(f"GIỮ BẢN SƠ BỘ  {file_name(form, ym, False)}: không thấy {name}")
                else:
                    pending.append((form, ym, False))
                    log(f"THIẾU  {name}: tìm bản sơ bộ")
                state.save()
                continue
            log(f"CHƯA ĐĂNG  {name}" if early else f"THIẾU  {name}: không thấy ở các ngày thường đăng")
        state.save()
    return "done"


def load(folder: Path, state: State, conn: Any, store: Any, tables: list[Table], again: list[str] | None = None, log: Any = print) -> bool:
    """again: file names to load even if they were loaded before; an empty list means all."""
    from mi.ingest.runner import run_dataset
    # Oldest address first, so that a later table revises an earlier one and not the other way round.
    # Where the official or revised table is not on disk, the preliminary one counts.
    best = (file_name(*t) if not t[2] or (folder / file_name(*t)).exists() else file_name(t[0], t[1], False) for t in tables)
    names = sorted((n for n in best if n in state.data["urls"] and (folder / n).exists()),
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
        if s.rows_skipped:
            log(f"  bỏ qua: {skipped_note(folder / name)}")
        if s.error:
            log(f"  {s.error}")
        ok &= good
        if good and name not in state.data["loaded"]:
            state.data["loaded"].append(name)
            state.save()
    return ok


def settle(folder: Path, state: State, conn: Any, tables: list[Table], log: Any = print) -> None:
    """Compare each official or revised table with the preliminary one it replaces. A row that only the
    preliminary table has is no longer a Customs figure, so it stops being the latest value (it stays as history)."""
    done = state.data.setdefault("settled", [])
    for form, ym, final in tables:
        if not final:
            continue
        name, before = file_name(form, ym, True), folder / file_name(form, ym, False)
        if name in done or name not in state.data["loaded"] or not before.exists():
            continue
        old, _ = points_of(before)
        new, skipped = points_of(folder / name)
        changed = [k for k in old.keys() & new.keys() if old[k] != new[k]]
        gone = sorted(old.keys() - new.keys(), key=str)
        text = f"{len(changed)}/{len(old)} số đổi, {len(new.keys() - old.keys())} dòng mới, {len(gone)} dòng bị bỏ"
        big = max(changed, key=lambda k: abs(new[k] - old[k]), default=None)
        if big:
            text += f"; đổi nhiều nhất {big[0]} {big[1]} {big[4]}: {old[big]:,.0f} -> {new[big]:,.0f}"
        if gone and (skipped or len(gone) > len(old) // 10):
            log(f"XEM LẠI  {name}: {text}. Chưa bỏ dòng nào: {', '.join(' '.join(map(str, k)) for k in gone[:5])}")
            continue
        for partner, code, start, freq, dims in gone:
            conn.execute("""UPDATE obs.trade_flows t SET is_latest = false
                FROM catalog.source_datasets d, ref.geographies g, ref.classification_codes c
                WHERE d.dataset_id = t.dataset_id AND d.dataset_code = %s AND g.geo_id = t.partner_geo_id AND g.code = %s
                  AND c.class_id = t.class_id AND c.code = %s AND t.flow_code = %s AND t.period_start = %s
                  AND t.frequency = %s AND t.dimensions = %s::jsonb AND t.is_latest AND t.is_preliminary""",
                         (DATASET, partner, code, "M" if form in ("016.T", "021.T") else "X", start, freq, dims))
        conn.commit()
        done.append(name)
        state.save()
        log(f"SO VỚI SƠ BỘ  {name}: {text}")


def points_of(path: Path) -> tuple[dict[tuple[Any, ...], Any], list[dict[str, Any]]]:
    from mi.connectors import customs
    points, skipped = customs.to_points(customs.parse_tables(customs.pdf_words(path.read_bytes())))
    return ({(p.partner[1], p.commodity[1], p.period_start, p.frequency, json.dumps(p.dimensions, sort_keys=True)):
             p.value_usd for p in points}, skipped)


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
        if not args.no_load:
            settle(folder, state, conn, tables)
    have = {t: next((n for n in ([file_name(*t)] + ([file_name(t[0], t[1], False)] if t[2] else []))
                     if (folder / n).exists()), None) for t in tables}
    for flow in args.flow:
        mine = [have[t] for t in tables if t in wanted(today, flow)]
        got = [n for n in mine if n]
        print(f"{'Nhập khẩu' if flow == 'M' else 'Xuất khẩu'}: có {len(got)}/{len(mine)} biểu tháng "
              f"({sum('chinhthuc' in n for n in got)} chính thức, {sum('dieuchinh' in n for n in got)} điều chỉnh, "
              f"còn lại sơ bộ), đã nạp {sum(n in state.data['loaded'] for n in got)}.")
    if result != "done":
        print({"limit": "Hết lượt tải hôm nay: chạy lại vào ngày mai để tải tiếp.",
               "stopped": "Việc tải bị dừng giữa chừng, xem dòng DỪNG ở trên."}[result])
    if not ok or result == "stopped":
        return 1
    return 2 if result == "limit" else 0 if all(have.values()) else 3


if __name__ == "__main__":
    sys.exit(main())
