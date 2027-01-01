"""Figures of industries as they were published, one line for each source.

Nothing is calculated: agencies revise the year before without publishing it again, and two of them count the same thing
differently. So growth is shown only where a source gives it, and every line names its source."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from mi.agents.evidence.domain.claims import Claim
from mi.agents.evidence.domain.facts import Fact, Period
from mi.agents.figures.application.trade_figures import Answer, citations
from mi.agents.figures.domain.sector_question import Indicator, SectorQuestion
from mi.harness.application.ports import GatewayTools

HOME = "VNM"
OLDEST = 10                           # years to look back when the question names none
YEARS = 5                             # shown when it asks how things went over the years
UNITS = {"USD": "USD", "VND_BN": "nghìn tỷ đồng", "TONNE": "tấn", "TEU": "TEU", "VESSEL_CALL": "lượt tàu",
         "STORE": "cửa hàng", "COUNT": "", "INDEX_POINT": "điểm"}      # any other is written with its name


@dataclass(frozen=True)
class Published:
    """What one source says about one indicator, country and period."""
    publisher: str
    period: Period
    value: Decimal | None             # None: only the growth is published
    growth: Decimal | None
    note: str | None
    estimate: bool
    evidence_ids: tuple[str, ...]


def read_sectors(gateway: GatewayTools, q: SectorQuestion, this_year: int) -> Answer:
    claims, notes, partial = [], [], False
    for indicator in q.indicators:
        for geo, country in q.countries.items():
            if geo not in indicator.geos:
                continue
            where = f" của {country}" if len(q.countries) > 1 else ""
            chosen, missing = _asked_for(_published(gateway, indicator, geo, q, this_year), q, this_year)
            claims += [_claim(indicator, where, p) for p in chosen]
            notes += [f"{indicator.name}{where}: {text}" for text in missing]
            partial = partial or not chosen
            if len({p.publisher for p in chosen}) > 1:
                notes.append(f"{indicator.name}: mỗi nguồn đếm một cách, không cộng hay so nguồn này với nguồn kia.")
    return Answer(claims, notes, citations(gateway, claims), is_list=True, partial=partial)


def _published(gateway: GatewayTools, indicator: Indicator, geo: str, q: SectorQuestion, this_year: int
               ) -> list[Published]:
    """One for each source and period. The same source can have a figure in two datasets: the first is kept."""
    years = [p.year for p in q.periods] or [this_year - OLDEST, this_year]

    def rows_of(code: str | None) -> dict[tuple[str, str, str], dict[str, Any]]:
        if code is None:
            return {}
        found = gateway.call("query_metric", metric=code, geo=geo, period_from=f"{min(years)}-01-01",
                             period_to=f"{max(years)}-12-31", limit=200)["rows"]
        return {(r["publisher"], r["period_start"], r["period_end"]): r for r in reversed(found)
                if r["value"] is not None}

    values, growths = rows_of(indicator.code), rows_of(indicator.growth)
    return [_joined(values.get(key), growths.get(key)) for key in sorted(values | growths)]


def _joined(value: dict[str, Any] | None, growth: dict[str, Any] | None) -> Published:
    rows = [r for r in (value, growth) if r]
    period = Period(*(date.fromisoformat(rows[0][day]) for day in ("period_start", "period_end")))
    return Published(rows[0]["publisher"], period, *(r and Decimal(str(r["value"])) for r in (value, growth)),
                     " ".join(dict.fromkeys(r["note"] for r in rows if r["note"])) or None,
                     any(_is_estimate(r) for r in rows), tuple(r["evidence_id"] for r in rows))


def _is_estimate(row: dict[str, Any]) -> bool:
    """Also what was published before the period was over."""
    return row["is_estimate"] or bool(row["release_date"]) and row["release_date"] <= row["period_end"]


def _asked_for(found: list[Published], q: SectorQuestion, this_year: int) -> tuple[list[Published], list[str]]:
    """What to show, and what to say of the periods nobody has a figure for."""
    if not q.periods:
        yearly = [p for p in found if p.period.months == 12 and p.period.start.year >= this_year - YEARS]
        return _by_period({*(yearly if q.every_year else ()), *_latest(found)}), []
    chosen, missing = set(), []
    for asked in q.periods:
        exact = [p for p in found if asked.is_asked(p.period)]
        nearest = [] if exact else _latest(p for p in found if p.period.start.year == asked.year)
        if not exact:
            missing.append(f"chưa có số {asked}{f', nên lấy kỳ gần nhất của {asked.year}' if nearest else ''}.")
        chosen.update(exact or nearest)
    return _by_period(chosen), missing


def _latest(found: Iterable[Published]) -> list[Published]:
    """The newest of each source; of two that end on one day, the longer."""
    newest: dict[str, Published] = {}
    for p in sorted(found, key=lambda p: (p.period.end, p.period.months)):
        newest[p.publisher] = p
    return list(newest.values())


def _by_period(chosen: Iterable[Published]) -> list[Published]:
    return sorted(chosen, key=lambda p: (p.period.start.year, p.period.end, p.period.start, p.publisher))


def _claim(indicator: Indicator, where: str, p: Published) -> Claim:
    parts = [] if p.value is None else [_written(p.value, indicator)]
    if p.growth is not None:
        parts.append(f"{'tăng' if p.growth >= 0 else 'giảm'} {_number(abs(p.growth))}% so với cùng kỳ")
    remarks = [p.note.rstrip(".")] if p.note else []
    if p.estimate and "ước tính" not in (p.note or "").lower():
        remarks.insert(0, "Số ước tính")
    fact = Fact(p.growth if p.value is None else p.value, "as published", (p.period,), p.evidence_ids)
    source = "; ".join([p.publisher, *remarks])
    return Claim(f"- {indicator.name}{where}, {p.period}: {', '.join(parts)} ({source}).", (fact,), caveat=p.note or "")


def _written(value: Decimal, indicator: Indicator) -> str:
    """In thousands, millions or billions, as an answer prints it."""
    if indicator.unit == "PCT":
        return f"{_number(value)}%"
    unit, size, digits = UNITS.get(indicator.unit, indicator.unit_name.lower()), "", 2
    if indicator.unit == "VND_BN":
        value /= 1000
    elif value >= 10**9:
        value, size, digits = value / 10**9, "tỷ", 3
    elif value >= 10**6:
        value, size = value / 10**6, "triệu"
    return " ".join(part for part in (_number(value, digits), size, unit) if part)


def _number(value: Decimal, digits: int = 2) -> str:
    """At most that many decimals, without zeros at the end."""
    whole, _, decimals = f"{value:,.{digits}f}".partition(".")
    decimals = decimals.rstrip("0")
    return whole.replace(",", ".") + (f",{decimals}" if decimals else "")
