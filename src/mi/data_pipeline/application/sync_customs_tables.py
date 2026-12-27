"""Keep the Customs trade tables complete from January 2024 on: download what is missing, load it, and drop
preliminary rows that the official table no longer has.

The best table of each month is loaded: official, else revised, else preliminary. Files already on disk and
addresses already tried are skipped, so a download that hits the daily limit goes on the next day."""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from mi.data_pipeline.application.ports.sources import FetchFailed, HttpClient, PolicyBlocked, QuotaReached
from mi.data_pipeline.application.ports.storage import TableFolder
from mi.data_pipeline.application.run_dataset import DatasetRunner
from mi.data_pipeline.domain.customs_tables import Table, TableCatalog, day_of
from mi.data_pipeline.domain.observations import TradePoint

DATASET = "VN_CUSTOMS_TRADE_MONTHLY"
RESERVED_REQUESTS = 5                 # of the daily limit, left for other loads
NOT_THERE = (400, 404, 410)
REFUSED = (401, 403)

DownloadResult = Literal["done", "limit", "stopped"]
Log = Callable[[str], Any]
ReadPoints = Callable[[bytes], tuple[list[TradePoint], list[dict[str, Any]]]]      # (points, skipped rows)


class _Stop(Exception):
    def __init__(self, result: DownloadResult):
        self.result = result


@dataclass
class CustomsDownload:
    folder: TableFolder
    catalog: TableCatalog
    http: HttpClient
    today: date
    log: Log = print
    _refusals: int = 0

    def run(self, tables: list[Table]) -> DownloadResult:
        pending = [t for t in tables if not self.folder.exists(self.catalog.file_name(t))]
        found = self.folder.progress["urls"]
        try:
            while pending:
                # A table whose other side is found costs one request, so these go first.
                easy = (i for i, t in enumerate(pending) if self.catalog.twin_name(t) in found)
                table = pending.pop(next(easy, 0))
                if not self._get(table) and table.final and self._fall_back(table):
                    pending.append(table._replace(final=False))
                self.folder.save_progress()
        except _Stop as stop:
            self.folder.save_progress()
            return stop.result
        return "done"

    def _get(self, table: Table) -> bool:
        """Try the table's addresses until one answers with a PDF. True also when it may still come."""
        name = self.catalog.file_name(table)
        progress = self.folder.progress
        too_early = False
        for url in self.catalog.candidates(table, progress["urls"], set(progress["missing"])):
            if day_of(url) > self.today:
                too_early = True
            elif url not in progress["missing"]:
                body = self._request(url)
                if body is None:
                    continue
                if body[:4] == b"%PDF":
                    self.folder.write(name, body)
                    progress["urls"][name] = url
                    self.log(f"OK     {name}  {len(body) / 1e6:.1f} MB  {url}")
                    return True
                if day_of(url) < self.today:             # today's table may still come
                    progress["missing"].append(url)
        if too_early:
            self.log(f"CHƯA ĐĂNG  {name}")
        elif not table.final:
            self.log(f"THIẾU  {name}: không thấy ở các ngày thường đăng")
        return too_early

    def _request(self, url: str) -> bytes | None:
        """The body, empty when nothing is there, or None when this address was refused and may work later."""
        try:
            body = self.http.get(url, {"Accept": "application/pdf"}).body
        except PolicyBlocked as exc:
            self.log(f"DỪNG: {exc}")
            raise _Stop("limit" if isinstance(exc, QuotaReached) else "stopped") from exc
        except FetchFailed as exc:
            self._refusals = self._refusals + 1 if exc.status in REFUSED else 0
            if self._refusals in (1, 2):                 # maybe this address only
                return None
            if exc.status not in NOT_THERE:
                self.log(f"DỪNG: trang Hải quan không trả biểu ({exc})")
                raise _Stop("stopped") from exc
            body = b""
        finally:
            self.folder.progress["requests"][self.today.isoformat()] = self.http.used_today
        self._refusals = 0
        return body

    def _fall_back(self, table: Table) -> bool:
        """An official or revised table is not at its address: whether to look for the preliminary one."""
        name, before = self.catalog.file_name(table), self.catalog.preliminary_name(table)
        if self.folder.exists(before):
            self.log(f"GIỮ BẢN SƠ BỘ  {before}: không thấy {name}")
            return False
        self.log(f"THIẾU  {name}: tìm bản sơ bộ")
        return True


@dataclass
class CustomsLoad:
    folder: TableFolder
    catalog: TableCatalog
    runner: DatasetRunner
    read_points: ReadPoints
    log: Log = print

    def best_name(self, table: Table) -> str | None:
        """The file to use for a month: where the official or revised one is not on disk, the preliminary one."""
        names = [self.catalog.file_name(table)]
        if table.final:
            names.append(self.catalog.preliminary_name(table))
        return next((n for n in names if self.folder.exists(n)), None)

    def load(self, tables: list[Table], again: list[str] | None = None) -> bool:
        """again: file names to load even if they were loaded before; an empty list means all."""
        urls, loaded = self.folder.progress["urls"], self.folder.progress["loaded"]
        # Oldest address first, so that a later table revises an earlier one and not the other way round.
        names = sorted((n for n in map(self.best_name, tables) if n in urls), key=lambda n: (day_of(urls[n]), n))
        ok = True
        for name in names:
            if name in loaded and (again is None or (again and name not in again)):
                continue
            if not self._load_one(name, urls[name]):
                ok = False
            elif name not in loaded:
                loaded.append(name)
                self.folder.save_progress()
        return ok

    def _load_one(self, name: str, url: str) -> bool:
        s = self.runner.run(DATASET, config_override={"files": [self.folder.path(name)], "source_urls": [url]})
        self.log(f"{s.state:16} {name}: rows new {s.rows_new}, revised {s.rows_revised}, "
                 f"unchanged {s.rows_unchanged}, skipped {s.rows_skipped}")
        for c in s.checks:
            if c["outcome"] != "pass":
                detail = json.dumps(c["detail"], ensure_ascii=False, default=str)[:600]
                self.log(f"  DQ {c['outcome']} {c['check_code']}: {detail}")
        if s.rows_skipped:
            self.log(f"  bỏ qua: {self._skipped_note(name)}")
        if s.error:
            self.log(f"  {s.error}")
        return s.ok and s.records_fetched == 1

    def _skipped_note(self, name: str) -> str:
        """What the source could not use in a file, for the log."""
        _, skipped = self.read_points(self.folder.read(name))
        seen = {json.dumps({k: v for k, v in s.items() if k != "page"}, ensure_ascii=False, sort_keys=True)
                for s in skipped}
        return "; ".join(sorted(seen))[:900] or "không rõ, xem ingest.ingestion_runs"

    def settle(self, tables: list[Table]) -> None:
        """Compare each official or revised table with the preliminary one it replaces. A row that only the
        preliminary table has is no longer a Customs figure, so it stops being the latest value (it stays as
        history)."""
        settled = self.folder.progress["settled"]
        for table in tables:
            if not table.final:
                continue
            name, before = self.catalog.file_name(table), self.catalog.preliminary_name(table)
            if name in settled or name not in self.folder.progress["loaded"] or not self.folder.exists(before):
                continue
            if self._settle_one(table, name, before):
                settled.append(name)
                self.folder.save_progress()

    def _settle_one(self, table: Table, name: str, before: str) -> bool:
        old, _ = self._values(before)
        new, skipped = self._values(name)
        changed = [k for k in old.keys() & new.keys() if old[k] != new[k]]
        gone = sorted(old.keys() - new.keys(), key=str)
        text = f"{len(changed)}/{len(old)} số đổi, {len(new.keys() - old.keys())} dòng mới, {len(gone)} dòng bị bỏ"
        big = max(changed, key=lambda k: abs(new[k] - old[k]), default=None)
        if big:
            text += f"; đổi nhiều nhất {big[0]} {big[1]} {big[4]}: {old[big]:,.0f} -> {new[big]:,.0f}"
        if gone and (skipped or len(gone) > len(old) // 10):
            examples = ", ".join(" ".join(map(str, k)) for k in gone[:5])
            self.log(f"XEM LẠI  {name}: {text}. Chưa bỏ dòng nào: {examples}")
            return False
        for partner, commodity, start, frequency, dimensions in gone:
            self.runner.uow.observations.retire_preliminary_trade(
                DATASET, partner=partner, commodity=commodity, flow=table.flow, period_start=start,
                frequency=frequency, dimensions=dimensions)
        self.runner.uow.commit()
        self.log(f"SO VỚI SƠ BỘ  {name}: {text}")
        return True

    def _values(self, name: str) -> tuple[dict[tuple[Any, ...], Any], list[dict[str, Any]]]:
        points, skipped = self.read_points(self.folder.read(name))
        return ({(p.partner[1], p.commodity[1], p.period_start, p.frequency,
                  json.dumps(p.dimensions, sort_keys=True)): p.value_usd for p in points}, skipped)
