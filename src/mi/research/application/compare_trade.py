"""Exports or imports of one commodity group, one year against another, in checked statements.

Only the same months are compared, from one source: when the later year is not over, its latest year-to-date
figures stand against the same months of the year before."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from mi.research.application.ports import GatewayTools
from mi.research.domain.claims import Claim, unbacked, write
from mi.research.domain.facts import Fact, Period, change, unit_price

SOURCE = "VN_CUSTOMS_TRADE_MONTHLY"
FLOWS = {"X": "Xuất khẩu", "M": "Nhập khẩu"}


@dataclass(frozen=True)
class TradeQuestion:
    commodity: str                    # code and name of the group, as find_codes gives them
    commodity_name: str
    partner: str
    partner_name: str
    flow: str
    year: int
    against: int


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
    rows = _rows(gateway, question, question.year)
    if not rows:
        return Answer([], [f"Chưa có số liệu {question.year} cho câu hỏi này."], [])
    new = max(rows, key=lambda r: r.period.months)
    old = next((r for r in _rows(gateway, question, question.against) if r.period.months == new.period.months), None)
    notes = _notes(question, new, old)
    written = _claims(question, new, old)
    claims = [c for c in written if not unbacked(c)]
    if len(claims) < len(written):
        notes.append(f"Đã bỏ {len(written) - len(claims)} ý có số không khớp với nguồn.")
    evidence = dict.fromkeys(e for c in claims for f in c.facts for e in f.evidence_ids)
    return Answer(claims, notes, list(dict.fromkeys(_citation(gateway, e) for e in evidence)))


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


def _claims(q: TradeQuestion, new: _Row, old: _Row | None) -> list[Claim]:
    goods = q.commodity_name.lower()
    what = f"{FLOWS[q.flow]} {goods}"
    if q.partner != "WLD":
        what += f" {'sang' if q.flow == 'X' else 'từ'} {q.partner_name}"
    if old is None:
        return [Claim(f"{what} {new.period} đạt {write(new.value)}.", (new.value,), (goods,))]
    claims = [_comparison(f"{what} {new.period}", new.value, old.value, goods)]
    if new.weight and old.weight:
        claims += [_comparison("Về lượng", new.weight, old.weight),
                   _comparison("Giá bình quân tính từ hai số trên", unit_price(new.value, new.weight),
                               unit_price(old.value, old.weight))]
    return claims


def _comparison(what: str, new: Fact, old: Fact, *names: str) -> Claim:
    growth = change(new, old)
    way = "tăng" if growth.value >= 0 else "giảm"
    return Claim(f"{what}: {write(new)}, {way} {write(growth)} so với {write(old)} của {old.periods[0]}.",
                 (new, old, growth), names)


def _notes(q: TradeQuestion, new: _Row, old: _Row | None) -> list[str]:
    notes = []
    if new.period.months < 12:
        notes.append(f"Chưa có số cả năm {q.year}; số mới nhất là {new.period}.")
    if preliminary := [str(r.period.start.year) for r in (new, old) if r and r.preliminary]:
        notes.append(f"Số {' và '.join(preliminary)} là số sơ bộ, có thể được điều chỉnh.")
    if old is None:
        notes.append(f"Không có số cùng kỳ {q.against} để so sánh.")
    return notes


def _citation(gateway: GatewayTools, evidence_id: str) -> str:
    return gateway.call("get_evidence", evidence_id=evidence_id)["citation"]
