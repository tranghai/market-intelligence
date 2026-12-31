"""Numbers an answer may use: read from the data, or calculated from numbers that were."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

# %: growth; share: percent of a whole. as published: in the unit of its indicator, never calculated with.
Unit = Literal["USD", "kg", "piece", "USD/tonne", "%", "share", "as published"]


class NotComparable(ValueError):
    """Two numbers that must not be set against each other."""


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @property
    def months(self) -> int:
        return (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1

    def __str__(self) -> str:
        if self.months == 1:
            return f"tháng {self.start.month}/{self.start.year}"
        if self.start.month > 1 and self.months == 3 and self.end.month % 3 == 0:
            return f"quý {self.end.month // 3}/{self.start.year}"
        if self.start.month > 1:
            return f"từ tháng {self.start.month} đến tháng {self.end.month}/{self.end.year}"
        return f"năm {self.start.year}" if self.months == 12 else f"{self.months} tháng đầu năm {self.start.year}"


@dataclass(frozen=True)
class Fact:
    value: Decimal
    unit: Unit
    periods: tuple[Period, ...]
    evidence_ids: tuple[str, ...]


def change(new: Fact, old: Fact) -> Fact:
    """Growth in percent from old to new, for the same months of two years."""
    if new.unit != old.unit:
        raise NotComparable(f"{new.unit} against {old.unit}")
    if [(p.start.month, p.end.month) for p in new.periods] != [(p.start.month, p.end.month) for p in old.periods]:
        raise NotComparable("periods with different months")
    if not old.value:
        raise NotComparable("growth from zero")
    return _from(new, old, (new.value / old.value - 1) * 100, "%", new.periods + old.periods)


def unit_price(value: Fact, weight: Fact) -> Fact:
    """Average USD for a tonne."""
    if (value.unit, weight.unit) != ("USD", "kg") or value.periods != weight.periods or not weight.value:
        raise NotComparable("a price needs USD and a weight of the same period")
    return _from(value, weight, value.value / weight.value * 1000, "USD/tonne", value.periods)


def share(part: Fact, whole: Fact) -> Fact:
    """Percent of the whole, for one period."""
    if part.unit != whole.unit or part.periods != whole.periods or not whole.value:
        raise NotComparable("a share needs a part and a whole of the same period")
    return _from(part, whole, part.value / whole.value * 100, "share", part.periods)


def difference(a: Fact, b: Fact) -> Fact:
    """a less b, also for periods of different length."""
    if a.unit != b.unit:
        raise NotComparable(f"{a.unit} against {b.unit}")
    return _from(a, b, a.value - b.value, a.unit, tuple(dict.fromkeys(a.periods + b.periods)))


def _from(a: Fact, b: Fact, value: Decimal, unit: Unit, periods: tuple[Period, ...]) -> Fact:
    return Fact(value, unit, periods, tuple(dict.fromkeys(a.evidence_ids + b.evidence_ids)))
