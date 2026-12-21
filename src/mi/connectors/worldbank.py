"""World Bank Indicators API (v2) connector. Draft by Claude, 2026-12-21.

Config (catalog.connector_configs.config):
  {"country": "VNM", "indicators": ["TX.VAL.MRCH.CD.WT", ...], "start_year": 2015}
One raw record per indicator and page. The API's "lastupdated" date becomes the release date.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterator

from mi.connectors.contract import FetchContext, IndicatorPoint, ParsedBatch, RawRecord, Release

BASE = "https://api.worldbank.org/v2"


class IndicatorConnector:
    source_code = "WORLDBANK"

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        return [{"indicator": code} for code in ctx.config.get("indicators", [])]

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        country = ctx.config.get("country", "VNM")
        start = int(ctx.config.get("start_year", 2015))
        end = date.today().year
        for code in ctx.config.get("indicators", []):
            page, pages = 1, 1
            while page <= pages:
                url = (f"{BASE}/country/{country}/indicator/{code}"
                       f"?format=json&date={start}:{end}&per_page=1000&page={page}")
                resp = http.get(url)
                body = json.loads(resp.body)
                meta = body[0] if isinstance(body, list) and body else {}
                if "message" in meta:
                    raise ValueError(f"World Bank API error for {code}: {meta['message']}")
                pages = int(meta.get("pages") or 1)
                updated = meta.get("lastupdated")
                yield RawRecord(
                    source_url=url, fetched_at=datetime.now(timezone.utc),
                    content_type="application/json", payload=resp.body,
                    file_name=f"{code}_p{page}.json", http_status=resp.status,
                    release=Release(date.fromisoformat(updated) if updated else None, None),
                    meta={"indicator": code, "page": page},
                )
                page += 1

    def parse(self, record: RawRecord) -> ParsedBatch:
        body = json.loads(record.payload)
        rows = body[1] if isinstance(body, list) and len(body) > 1 and body[1] else []
        out = ParsedBatch()
        for row in rows:
            year = str(row.get("date", ""))
            if not year.isdigit():
                out.skipped.append({"reason": "period_not_a_year", "date": year})
                continue
            if row.get("value") is None:
                continue  # the API lists every year, empty ones too
            y = int(year)
            out.indicators.append(IndicatorPoint(
                indicator=("WB", row["indicator"]["id"]),
                geo=("ISO3166", row["countryiso3code"]),
                period_start=date(y, 1, 1), period_end=date(y, 12, 31), frequency="Y",
                value=Decimal(str(row["value"])), reference_period=year,
                locator={"indicator": row["indicator"]["id"], "date": year},
            ))
        return out

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        dates = [r.release.release_date.isoformat() for r in fetched if r.release and r.release.release_date]
        return {"lastupdated": max(dates)} if dates else dict(ctx.cursor or {})
