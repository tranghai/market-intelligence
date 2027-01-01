"""Rows of the gateway's query_metric as facts, for the period a question asks about."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from mi.agents.evidence.domain.claims import Claim, Sentence
from mi.agents.evidence.domain.facts import Fact, Period
from mi.agents.figures.domain.trade_question import WORLD, TradeQuestion
from mi.harness.application.ports import GatewayTools

SOURCE = "VN_CUSTOMS_TRADE_MONTHLY"
FLOWS = {"X": "xuất khẩu", "M": "nhập khẩu"}


@dataclass(frozen=True)
class Answer:
    claims: list[Claim]
    notes: list[str]                  # what the reader must know, and what is missing
    sources: list[str]
    is_list: bool = False             # shown as code wrote it: a model would only copy it
    partial: bool = False             # something asked has no figure; the notes say what

    def evidence_of(self, draft: list[Sentence]) -> dict[str, tuple[str, ...]]:
        return {s.text: _evidence([self.claims[n - 1] for n in s.claims]) for s in draft}

    def as_written(self) -> dict[str, tuple[str, ...]]:
        """The statements of code, each with its evidence."""
        return {c.text: _evidence([c]) for c in self.claims}

    def caveats(self) -> dict[str, str]:
        return {c.text: c.caveat for c in self.claims if c.caveat}


@dataclass(frozen=True)
class Figures:
    value: Fact
    weight: Fact | None
    pieces: Fact | None
    period: Period
    preliminary: bool
    owner: str | None
    commodity: str
    commodity_parent: str | None      # the group this one is already counted in
    commodity_name: str
    partner: str
    partner_name: str


def figures_of(gateway: GatewayTools, q: TradeQuestion, year: int) -> list[Figures]:
    """Every month alone, the first months together and the full year, for one commodity and market."""
    found = gateway.call("query_metric", partner=[q.partner], commodity=[q.commodity], flow=q.flow, dataset=SOURCE,
                         dimensions="any", period_from=f"{year}-01-01", period_to=f"{year}-12-31", limit=200)
    return [f for r in found["rows"] if (f := _figures(r))]


def asked_for(rows: list[Figures], months: int | None, month: int | None, owner: str | None = None) -> Figures | None:
    """The figures of that month, or of that many first months; without either, those that cover most of the year."""
    def fits(period: Period) -> bool:
        if month is not None:
            return period.months == 1 and period.start.month == month
        return period.start.month == 1 and months in (None, period.months)
    return max((f for f in rows if f.owner == owner and fits(f.period)), key=lambda f: f.period.months, default=None)


def parts_of(gateway: GatewayTools, q: TradeQuestion, period: Period, *, markets: bool) -> list[Figures]:
    """The same period for every market of a commodity, or for every group of goods with a market."""
    chosen = {"commodity": [q.commodity]} if markets else {"partner": [q.partner]}
    first_months = {} if q.month or period.months == 12 else {"ytd_months": period.months}
    found = gateway.call("query_metric", **chosen, flow=q.flow, dataset=SOURCE, limit=200, dimensions=first_months,
                         frequency="Y" if period.months == 12 else "M",
                         period_from=str(period.start), period_to=str(period.end))
    rows = [f for r in found["rows"] if (f := _figures(r)) and f.period == period and f.owner is None]
    return [f for f in rows if (f.partner if markets else f.commodity) != (WORLD[0] if markets else q.commodity)]


def _evidence(claims: list[Claim]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(e for c in claims for f in c.facts for e in f.evidence_ids))


def subject(q: TradeQuestion) -> str:
    return f"{FLOWS[q.flow]} {q.commodity_name.lower()}{with_market(q)}"


def with_market(q: TradeQuestion) -> str:
    return "" if q.partner == WORLD[0] else f" {'sang' if q.flow == 'X' else 'từ'} {q.partner_name}"


def nothing_for(q: TradeQuestion) -> Answer:
    period = f"tháng {q.month}/{q.year}" if q.month else f"{q.months} tháng đầu năm {q.year}" if q.months else q.year
    return Answer([], [f"Chưa có số liệu {period} của {subject(q)}."], [], partial=True)


def notes_on(q: TradeQuestion, new: Figures, old: Figures | None) -> list[str]:
    notes = []
    if new.period.months < 12 and q.months is None and q.month is None:
        notes.append(f"Chưa có số cả năm {q.year}; số mới nhất là {new.period}.")
    for preliminary, status in ((True, "sơ bộ, có thể được điều chỉnh"), (False, "chính thức")):
        if years := [str(f.period.start.year) for f in (new, old) if f and f.preliminary == preliminary]:
            notes.append(f"Số {' và '.join(years)} là số {status}.")
    if q.against and old is None:
        notes.append(f"Không có số cùng kỳ {q.against} để so sánh.")
    return notes


def citations(gateway: GatewayTools, claims: list[Claim]) -> list[str]:
    """One line for each file, with every page that was used."""
    pages: dict[tuple[str, str], list[str]] = {}
    for e in _evidence(claims):
        before, page, after = re.fullmatch(r"(.*?)(?:, trang (\d+))?(, https?:.*)?",
                                           gateway.call("get_evidence", evidence_id=e)["citation"]).groups()
        pages.setdefault((before, after or ""), []).extend([page] if page else [])
    return [before + (f", trang {', '.join(sorted(set(used), key=int))}" if used else "") + after
            for (before, after), used in pages.items()]


def _figures(r: dict[str, Any]) -> Figures | None:
    """None for a breakdown that no question asks about."""
    breakdown = set(r["dimensions"]) - {"ownership"}
    if breakdown - {"ytd_months"}:
        return None
    period = Period(date.fromisoformat(r["period_start"]), date.fromisoformat(r["period_end"]))

    def fact(value: Any, unit: Any) -> Fact | None:
        return Fact(Decimal(str(value)), unit, (period,), (r["evidence_id"],)) if value else None

    value = fact(r["value_usd"], "USD")
    return value and Figures(value, fact(r["net_weight_kg"], "kg"),
                             fact(r["quantity"], "piece") if r["quantity_unit"] == "COUNT" else None,
                             period, r["is_preliminary"], r["dimensions"].get("ownership"),
                             r["commodity"], r["commodity_parent"], r["commodity_name"],
                             r["partner"], r["partner_name"])
