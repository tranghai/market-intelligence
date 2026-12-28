"""Exports or imports of one commodity group in a year, alone or against another year, in checked statements.

Only the same months are compared, from one source: when the later year is not over, its latest year-to-date
figures stand against the same months of the other year."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from mi.research.application.ports import GatewayTools
from mi.research.domain.claims import Claim, unbacked, write
from mi.research.domain.facts import Fact, Period, change, unit_price
from mi.research.domain.trade_question import WORLD, TradeQuestion

SOURCE = "VN_CUSTOMS_TRADE_MONTHLY"
FLOWS = {"X": "xuất khẩu", "M": "nhập khẩu"}


@dataclass(frozen=True)
class Answer:
    claims: list[Claim]
    notes: list[str]                  # what the reader must know, and what is missing
    sources: list[str]


@dataclass(frozen=True)
class _Row:
    value: Fact
    weight: Fact | None
    period: Period
    preliminary: bool


def compare_trade(gateway: GatewayTools, question: TradeQuestion) -> Answer:
    new = _latest(_rows(gateway, question, question.year), question.months)
    if new is None:
        period = f"{question.months} tháng đầu năm {question.year}" if question.months else question.year
        return Answer([], [f"Chưa có số liệu {period} của {_subject(question)}."], [])
    old = _latest(_rows(gateway, question, question.against), new.period.months) if question.against else None
    notes = _notes(question, new, old)
    written = _claims(question, new, old)
    claims = [c for c in written if not unbacked(c)]
    if len(claims) < len(written):
        notes.append(f"Đã bỏ {len(written) - len(claims)} ý có số không khớp với nguồn.")
    evidence = dict.fromkeys(e for c in claims for f in c.facts for e in f.evidence_ids)
    return Answer(claims, notes, list(dict.fromkeys(_citation(gateway, e) for e in evidence)))


def _latest(rows: list[_Row], months: int | None) -> _Row | None:
    """The row for that many months; without months, the one that covers most of the year."""
    return max((r for r in rows if months in (None, r.period.months)), key=lambda r: r.period.months, default=None)


def _rows(gateway: GatewayTools, q: TradeQuestion, year: int) -> list[_Row]:
    """The full year and the year-to-date figures of that year."""
    found = gateway.call("query_metric", partner=[q.partner], commodity=[q.commodity], flow=q.flow, dataset=SOURCE,
                         dimensions="any", period_from=f"{year}-01-01", period_to=f"{year}-12-31", limit=200)
    return [_row(r) for r in found["rows"] if (r["frequency"] == "Y" and not r["dimensions"])
            or set(r["dimensions"]) == {"ytd_months"}]


def _row(r: dict[str, Any]) -> _Row:
    period = Period(date.fromisoformat(r["period_start"]), date.fromisoformat(r["period_end"]))
    weight = r["net_weight_kg"]
    return _Row(_fact(r["value_usd"], "USD", period, r), _fact(weight, "kg", period, r) if weight else None, period,
                r["is_preliminary"])


def _fact(value: Any, unit: Any, period: Period, r: dict[str, Any]) -> Fact:
    return Fact(Decimal(str(value)), unit, (period,), (r["evidence_id"],))


def _subject(q: TradeQuestion) -> str:
    market = "" if q.partner == WORLD[0] else f" {'sang' if q.flow == 'X' else 'từ'} {q.partner_name}"
    return f"{FLOWS[q.flow]} {q.commodity_name.lower()}{market}"


def _claims(q: TradeQuestion, new: _Row, old: _Row | None) -> list[Claim]:
    """Value, then weight and average price where there is a weight. Each names its subject, to be read alone."""
    figures = [("Trị giá", new.value, old and old.value)]
    if new.weight and (old is None or old.weight):
        figures += [("Lượng", new.weight, old and old.weight),
                    ("Giá bình quân", unit_price(new.value, new.weight), old and unit_price(old.value, old.weight))]
    names = (q.commodity_name.lower(),)
    return [_statement(f"{name} {_subject(q)}", now, before, names) for name, now, before in figures]


def _statement(what: str, new: Fact, old: Fact | None, names: tuple[str, ...]) -> Claim:
    if old is None:
        return Claim(f"{what} {new.periods[0]}: {write(new)}.", (new,), names)
    growth = change(new, old)
    way = "tăng" if growth.value >= 0 else "giảm"
    return Claim(f"{what} {new.periods[0]}: {write(new)}, {way} {write(growth)} so với {write(old)} của "
                 f"{old.periods[0]}.", (new, old, growth), names)


def _notes(q: TradeQuestion, new: _Row, old: _Row | None) -> list[str]:
    notes = []
    if new.period.months < 12 and q.months is None:
        notes.append(f"Chưa có số cả năm {q.year}; số mới nhất là {new.period}.")
    if preliminary := [str(r.period.start.year) for r in (new, old) if r and r.preliminary]:
        notes.append(f"Số {' và '.join(preliminary)} là số sơ bộ, có thể được điều chỉnh.")
    if q.against and old is None:
        notes.append(f"Không có số cùng kỳ {q.against} để so sánh.")
    return notes


def _citation(gateway: GatewayTools, evidence_id: str) -> str:
    return gateway.call("get_evidence", evidence_id=evidence_id)["citation"]
