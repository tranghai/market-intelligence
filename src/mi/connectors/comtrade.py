"""UN Comtrade connector (annual or monthly, HS). Draft by Claude, 2026-12-21.

With COMTRADE_API_KEY set it calls data/v1/get (the free Basic plan); without a key it
falls back to the public preview, which returns at most 500 rows per call.

Config (catalog.connector_configs.config), either side as reporter:
  Viet Nam reports:  {"reporterCode": "704", "flowCode": "X", "freq": "A", "cmdCode": [...]}
  Partners report:   {"partnerCode": "704", "flowCode": "M", "freq": "A", "cmdCode": [...],
                      "reporters": ["842", "156", ...]}
Optional: "start_year" (default 2022), "max_records" (preview cap, default 500).
One call, and one raw record, per year. Only totals are kept: customsCode C00, motCode 0,
partner2Code 0. The key is read from the env variable named in connector_configs.secret_ref
("env:COMTRADE_API_KEY"), never from the config.
"""
from __future__ import annotations

import calendar
import json
import os
import urllib.parse
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterator

from mi.connectors.contract import FetchContext, ParsedBatch, RawRecord, Release, TradePoint

DATA_URL = "https://comtradeapi.un.org/data/v1/get/C/{freq}/HS"
PREVIEW_URL = "https://comtradeapi.un.org/public/v1/preview/C/{freq}/HS"
WORLD = "W00"  # Comtrade's ISO-like code for partner 0 (World)


def _geo(iso: str) -> tuple[str, str]:
    return ("MI_AGG", "WLD") if iso == WORLD else ("ISO3166", iso)


def api_key(env_ref: str | None = None) -> str | None:
    name = (env_ref or "env:COMTRADE_API_KEY").removeprefix("env:")
    return (os.environ.get(name) or "").strip() or None


class PreviewConnector:
    source_code = "UNCOMTRADE"

    def _years(self, ctx: FetchContext) -> list[int]:
        start = int(ctx.config.get("start_year", 2022))
        return list(range(start, date.today().year))

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        return [{"period": y} for y in self._years(ctx)]

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        cfg = ctx.config
        freq = cfg.get("freq", "A")
        key = api_key(cfg.get("secret_ref"))
        base = (DATA_URL if key else PREVIEW_URL).format(freq=freq)
        params: dict[str, str] = {
            "flowCode": cfg["flowCode"],
            "cmdCode": ",".join(cfg.get("cmdCode", [])),
            "customsCode": "C00", "motCode": "0", "partner2Code": "0", "includeDesc": "false",
        }
        if "reporters" in cfg:
            params["reporterCode"] = ",".join(cfg["reporters"])
        elif "reporterCode" in cfg:
            params["reporterCode"] = cfg["reporterCode"]
        if "partnerCode" in cfg:
            params["partnerCode"] = cfg["partnerCode"]
        if key:
            params["maxRecords"] = "250000"
        headers = {"Ocp-Apim-Subscription-Key": key} if key else {}
        for year in self._years(ctx):
            q = dict(params, period=str(year))
            url = f"{base}?{urllib.parse.urlencode(q)}"
            resp = http.get(url, headers)
            # The key must not end up in the stored URL; it travels only in the header.
            yield RawRecord(
                source_url=url, fetched_at=datetime.now(timezone.utc),
                content_type="application/json", payload=resp.body,
                file_name=f"{cfg['flowCode']}_{freq}_{year}.json", http_status=resp.status,
                release=Release(datetime.now(timezone.utc).date(), str(year)),
                meta={"period": year, "preview": key is None,
                      "max_records": int(cfg.get("max_records", 500))},
            )

    def parse(self, record: RawRecord) -> ParsedBatch:
        body = json.loads(record.payload)
        out = ParsedBatch()
        if body.get("error"):
            out.skipped.append({"reason": "api_error", "detail": str(body["error"])[:300]})
            return out
        rows = body.get("data") or []
        if record.meta.get("preview") and len(rows) >= record.meta.get("max_records", 500):
            out.skipped.append({"reason": "preview_truncated", "rows": len(rows),
                                "detail": "preview returns at most 500 rows; set COMTRADE_API_KEY"})
        for row in rows:
            if str(row.get("customsCode", "C00")) != "C00" or int(row.get("motCode") or 0) != 0 \
                    or int(row.get("partner2Code") or 0) != 0:
                continue
            period = str(row.get("period", ""))
            if len(period) == 4 and period.isdigit():
                y = int(period)
                start, end, freq = date(y, 1, 1), date(y, 12, 31), "Y"
            elif len(period) == 6 and period.isdigit():
                y, m = int(period[:4]), int(period[4:])
                start, end, freq = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1]), "M"
            else:
                out.skipped.append({"reason": "bad_period", "period": period})
                continue
            rep, par = row.get("reporterISO"), row.get("partnerISO")
            if not rep or not par:
                out.skipped.append({"reason": "missing_iso", "reporterCode": row.get("reporterCode"),
                                    "partnerCode": row.get("partnerCode")})
                continue
            value = row.get("primaryValue")
            wgt = row.get("netWgt")
            out.trades.append(TradePoint(
                reporter=_geo(rep), partner=_geo(par), flow_code=row["flowCode"],
                commodity=("HS2022", str(row["cmdCode"])),
                period_start=start, period_end=end, frequency=freq,
                value_usd=None if value is None else Decimal(str(value)).quantize(Decimal("0.01")),
                net_weight_kg=None if wgt in (None, 0) else Decimal(str(wgt)),
                reference_period=period,
                locator={"reporterCode": row.get("reporterCode"), "partnerCode": row.get("partnerCode"),
                         "cmdCode": row.get("cmdCode"), "period": period},
            ))
        return out

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        periods = [r.meta["period"] for r in fetched]
        return {"last_periods": periods} if periods else dict(ctx.cursor or {})
