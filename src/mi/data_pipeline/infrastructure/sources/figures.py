"""Figures an agency gives in a sentence, copied by a person into registry/sector_figures.yaml:

  python -m mi ingest --dataset VN_PORT_FIGURES --file registry/sector_figures.yaml

One raw record for each page, so that a citation opens that page. Nothing is fetched. A number that is not written in
its own sentence is skipped with a reason: a typing mistake must not become a figure."""
from __future__ import annotations

import calendar
import json
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from mi.data_pipeline.application.ports.sources import HttpClient
from mi.data_pipeline.domain.ingestion import FetchContext, ParsedBatch, RawRecord, Release
from mi.data_pipeline.domain.observations import IndicatorPoint
from mi.data_pipeline.infrastructure.sources.nso import vn_number

VNM = ("ISO3166", "VNM")


def months_of(period: str) -> tuple[date, date, str]:
    """(first day, last day, frequency) of "2025", "2026-11" or "2026-01..2026-11"."""
    if re.fullmatch(r"\d{4}", period):
        return date(int(period), 1, 1), date(int(period), 12, 31), "Y"
    first, _, last = period.partition("..")
    (y1, m1), (y2, m2) = (map(int, part.split("-")) for part in (first, last or first))
    return date(y1, m1, 1), date(y2, m2, calendar.monthrange(y2, m2)[1]), "M"


class ReviewedFiguresConnector:
    whole_list = True                 # the file is the dataset: a figure taken out of it is withdrawn

    def fetch(self, ctx: FetchContext, http: HttpClient) -> Iterator[RawRecord]:
        for file in ctx.config.get("files") or []:
            pages = yaml.safe_load(Path(file).read_text(encoding="utf-8")).get(ctx.dataset_code) or []
            for n, page in enumerate(pages, 1):
                payload = json.dumps(page, ensure_ascii=False, default=str, sort_keys=True).encode()
                yield RawRecord(source_url=page["url"], fetched_at=datetime.now(UTC), content_type="application/json",
                                payload=payload, file_name=f"{ctx.dataset_code}_{n:02}.json",
                                release=Release(page.get("published"), None))

    def parse(self, record: RawRecord) -> ParsedBatch:
        page, out = json.loads(record.payload), ParsedBatch()
        for f in page["figures"]:
            if not re.search(rf"(?<![\d.,]){re.escape(f['written'])}(?![.,]?\d)", f["quote"]):
                out.skipped.append({"reason": "number_not_in_quote", "indicator": f["indicator"],
                                    "period": f["period"]})
                continue
            start, end, frequency = months_of(str(f["period"]))
            locator = {"quote": f["quote"], "printed_by": page["printed_by"], "note": f.get("note")}
            if page.get("published"):
                locator["published"] = page["published"]
            out.indicators.append(IndicatorPoint(
                indicator=("code", f["indicator"]), geo=VNM, period_start=start, period_end=end, frequency=frequency,
                value=vn_number(f["written"]) * Decimal(f.get("times", 1)), reference_period=str(f["period"]),
                locator=locator))
        return out

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        return dict(ctx.cursor or {})
