"""What a question about the figures of industries asks for, and which plans of a model are accepted."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from mi.agents.evidence.domain.facts import Period
from mi.agents.figures.domain.trade_question import NotLoaded, PlanRejected, month_or_first_months

MAX_INDICATORS = 8                    # each costs two tool calls for a country, and one for each source cited
MAX_PERIODS = 4


@dataclass(frozen=True)
class Indicator:
    code: str
    name: str
    unit: str
    unit_name: str
    counts: str                       # what is in it and what is not
    sectors: tuple[str, ...]
    geos: tuple[str, ...]             # the countries it has figures for
    growth: str | None                # the indicator with its published growth


@dataclass(frozen=True)
class AskedPeriod:
    """The year alone when nothing else is given."""
    year: int
    months: int | None = None         # the first months of the year
    month: int | None = None
    quarter: int | None = None

    def is_asked(self, period: Period) -> bool:
        first, length = 1, self.months or 12
        if self.quarter:
            first, length = self.quarter * 3 - 2, 3
        elif self.month:
            first, length = self.month, 1
        return (period.start.year, period.start.month, period.months) == (self.year, first, length)

    def __str__(self) -> str:
        if self.quarter:
            return f"quý {self.quarter}/{self.year}"
        if self.month:
            return f"tháng {self.month}/{self.year}"
        return f"{self.months} tháng đầu năm {self.year}" if self.months else f"năm {self.year}"


@dataclass(frozen=True)
class SectorPlan:
    """What a model read in a question. Nothing in it is trusted before sector_question."""
    indicators: tuple[str, ...]                  # none: no indicator says what is asked for
    periods: tuple[AskedPeriod, ...] = ()        # none: the latest figures
    every_year: bool = False                     # the last few years, one after the other


@dataclass(frozen=True)
class SectorQuestion:
    indicators: tuple[Indicator, ...]
    countries: Mapping[str, str]                 # code to name; Viet Nam first
    periods: tuple[AskedPeriod, ...]
    every_year: bool


def sector_question(plan: SectorPlan, offered: Mapping[str, Indicator], countries: Mapping[str, str], question: str,
                    this_year: int) -> SectorQuestion:
    codes = list(dict.fromkeys(plan.indicators))
    if not codes:
        names = "; ".join(i.name for i in offered.values()) or "chưa có gì"
        raise NotLoaded(f"Không có chỉ số ngành nào khớp với câu hỏi. Đang có: {names}.")
    if not set(codes) <= set(offered):
        raise PlanRejected("Không xác định được chỉ số ngành trong câu hỏi.")
    if len(codes) > MAX_INDICATORS or len(plan.periods) > MAX_PERIODS:
        raise PlanRejected(f"Mỗi lần chỉ trả lời được tối đa {MAX_INDICATORS} chỉ số ngành và {MAX_PERIODS} kỳ. "
                           "Bạn hãy tách câu hỏi.")
    periods = _named(tuple(dict.fromkeys(_as_worded(p, question) for p in plan.periods)), question)
    if not all(_exists(p) for p in periods):
        raise PlanRejected("Không xác định được kỳ số liệu trong câu hỏi.")
    if late := [p for p in periods if p.year > this_year]:
        raise NotLoaded(f"Hệ thống không có số {late[0]} và không tự dự báo.")
    indicators = tuple(offered[c] for c in codes)
    counted = {code: name for code, name in countries.items() if any(code in i.geos for i in indicators)}
    return SectorQuestion(indicators, counted, periods, plan.every_year and not periods)


def _named(periods: tuple[AskedPeriod, ...], question: str) -> tuple[AskedPeriod, ...]:
    """Without the year before that "so với cùng kỳ" compares with: the published growth already does."""
    if "cùng kỳ" not in question.lower():
        return periods
    return tuple(p for p in periods if str(p.year) in question) or periods


def _as_worded(period: AskedPeriod, question: str) -> AskedPeriod:
    months, month = month_or_first_months(period.months, period.month, question)
    return replace(period, months=None if months == 12 else months, month=month)


def _exists(p: AskedPeriod) -> bool:
    return (p.year >= 2000 and all(1 <= (m or 1) <= 12 for m in (p.months, p.month)) and 1 <= (p.quarter or 1) <= 4
            and sum(x is not None for x in (p.months, p.month, p.quarter)) <= 1)
