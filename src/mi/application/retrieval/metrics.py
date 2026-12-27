"""Numbers with their release and evidence."""
from __future__ import annotations

import json
from typing import Any

from mi.application.ports.retrieval import IndicatorQuery, MetricReader, PeriodFilter, TradeQuery

MAX_ROWS = 200
TRADE_NOTE = ("value_usd is FOB for exports (flow X) and CIF for imports (flow M), as the reporter records "
              "it; check reporter and dataset_code before comparing sources")


def _codes(value: list[str] | str | None) -> list[str]:
    return [v.upper() for v in ([value] if isinstance(value, str) else value or [])]


def _dimensions(value: Any) -> Any:
    if value in (None, "", {}):
        return {}
    return json.loads(value) if isinstance(value, str) and value != "any" else value


def query_metric(reader: MetricReader, metric: str = "trade", *, partner: list[str] | str | None = None,
                 commodity: list[str] | str | None = None, flow: str = "X", period_from: str | None = None,
                 period_to: str | None = None, frequency: str | None = None, dataset: str | None = None,
                 dimensions: Any = None, geo: str | None = None, limit: int = 100,
                 reporter: str = "VNM") -> dict[str, Any]:
    """metric "trade": trade flows, reported by Viet Nam unless reporter names another country (the partner
    mirror: reporter = the partner, partner = VNM; flow M, CIF, is what it bought from Viet Nam, flow X, FOB,
    what it sold to Viet Nam). Any other metric is an indicator code, ours or an external one such as a World
    Bank series, for geo (default VNM).
    dimensions: None means plain values only, "any" every breakdown, an object such as {"ytd_months": 11}
    keeps the rows containing it."""
    limit = max(1, min(int(limit), MAX_ROWS))
    # One row more than asked for shows whether there are more.
    period = PeriodFilter(period_from=period_from or None, period_to=period_to or None,
                          frequency=frequency.upper() if frequency else None, dataset=dataset or None,
                          dimensions=_dimensions(dimensions), limit=limit + 1)
    if metric == "trade":
        rows = reader.trade(TradeQuery((reporter or "VNM").upper(), flow.upper(), _codes(partner), _codes(commodity),
                                       period))
    else:
        rows = reader.indicator(IndicatorQuery(metric, (geo or "VNM").upper(), period))
    return {"metric": metric, "rows": rows[:limit], "row_count": min(len(rows), limit), "truncated": len(rows) > limit,
            "note": TRADE_NOTE if metric == "trade" else None}
