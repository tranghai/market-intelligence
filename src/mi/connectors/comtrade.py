"""UN Comtrade connector (annual or monthly, HS). Draft by Claude, 2026-12-21.

With COMTRADE_API_KEY set it calls data/v1/get (the free Basic plan); without a key it
falls back to the public preview, which returns at most 500 rows per call.

Config (catalog.connector_configs.config), either side as reporter:
  Viet Nam reports:  {"reporterCode": "704", "flowCode": ["X", "M"], "freq": "A", "cmdCode": [...]}
  Partners report:   {"partnerCode": "704", "flowCode": ["M", "X"], "freq": "A", "cmdCode": [...],
                      "reporters": ["842", "156", ...]}
The flow is the reporter's: a partner's M is Viet Nam's export, a partner's X is Viet Nam's import.
Optional: "start_year" (default 2022), "max_records" (preview cap, default 500).
One call, and one raw record, per flow and year. Only totals are kept: customsCode C00, motCode 0,
partner2Code 0. The key is read from the env variable named in connector_configs.secret_ref
("env:COMTRADE_API_KEY"), never from the config.

Country codes: calls ask for includeDesc=true; the first real run (2026-12-21) with
includeDesc=false came back with reporterISO and partnerISO empty on every row. If a row still has no ISO code, the numeric M49 code
is mapped with M49_TO_ISO3 (codes from Comtrade's partnerAreas.json reference, read
2026-12-21). Comtrade reports Taiwan as 490 "Other Asia, nes" (S19); it is loaded as TWN.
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

# Numeric Comtrade (M49-based) code -> ISO alpha-3, for the markets in ref.geographies.
M49_TO_ISO3 = {
    0: WORLD, 12: "DZA", 32: "ARG", 36: "AUS", 56: "BEL", 76: "BRA", 124: "CAN", 156: "CHN", 276: "DEU", 344: "HKG",
    360: "IDN", 380: "ITA", 392: "JPN", 410: "KOR", 414: "KWT", 458: "MYS", 490: "TWN", 528: "NLD", 608: "PHL", 643: "RUS", 699: "IND",
    702: "SGP", 704: "VNM", 724: "ESP", 764: "THA", 826: "GBR", 840: "USA", 842: "USA",
}
ISO_ALIASES = {"S19": "TWN"}  # Comtrade's "Other Asia, nes" is Taiwan's trade


def _iso(iso: Any, code: Any) -> str | None:
    """ISO alpha-3 for a row's reporter or partner, from the ISO field or the numeric code."""
    if isinstance(iso, str) and iso.strip():
        iso = iso.strip()
        return ISO_ALIASES.get(iso, iso)
    try:
        return M49_TO_ISO3.get(int(code))
    except (TypeError, ValueError):
        return None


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

    @staticmethod
    def _flows(cfg: dict[str, Any]) -> list[str]:
        flows = cfg["flowCode"]
        return [flows] if isinstance(flows, str) else list(flows)

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        return [{"flow": f, "period": y} for f in self._flows(ctx.config) for y in self._years(ctx)]

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        cfg = ctx.config
        freq = cfg.get("freq", "A")
        key = api_key(cfg.get("secret_ref"))
        base = (DATA_URL if key else PREVIEW_URL).format(freq=freq)
        params: dict[str, str] = {
            "cmdCode": ",".join(cfg.get("cmdCode", [])),
            "customsCode": "C00", "motCode": "0", "partner2Code": "0", "includeDesc": "true",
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
        for item in self.discover(ctx):
            flow, year = item["flow"], item["period"]
            q = dict(params, flowCode=flow, period=str(year))
            url = f"{base}?{urllib.parse.urlencode(q, safe=',')}"     # plain commas keep the long code list short
            resp = http.get(url, headers)
            # The key must not end up in the stored URL; it travels only in the header.
            yield RawRecord(
                source_url=url, fetched_at=datetime.now(timezone.utc),
                content_type="application/json", payload=resp.body,
                file_name=f"{flow}_{freq}_{year}.json", http_status=resp.status,
                release=Release(datetime.now(timezone.utc).date(), str(year)),
                meta={"period": year, "flow": flow, "preview": key is None,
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
            rep = _iso(row.get("reporterISO"), row.get("reporterCode"))
            par = _iso(row.get("partnerISO"), row.get("partnerCode"))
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
        periods = sorted({r.meta["period"] for r in fetched})
        return {"last_periods": periods} if periods else dict(ctx.cursor or {})
