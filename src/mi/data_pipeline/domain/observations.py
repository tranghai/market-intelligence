"""Numbers: one indicator value or one trade flow, and the outcome of loading them."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class IndicatorPoint:
    """One value for obs.indicator_observations."""
    indicator: tuple[str, str]        # ("code", "MERCH_EXPORT_VALUE_WDI") or ("WB", "TX.VAL.MRCH.CD.WT")
    geo: tuple[str, str]              # (code_system, code), e.g. ("ISO3166", "VNM")
    period_start: date
    period_end: date
    frequency: str                    # 'Y', 'Q', 'M', 'H', 'D'
    value: Decimal | None
    reference_period: str             # becomes obs.dataset_releases.reference_period
    unit_code: str | None = None      # None = the indicator's default unit
    locator: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TradePoint:
    """One value for obs.trade_flows."""
    reporter: tuple[str, str]
    partner: tuple[str, str]
    flow_code: str                    # 'X', 'M', 'RX', 'RM'
    commodity: tuple[str, str]        # (system_code, code), e.g. ("HS2022", "0901")
    period_start: date
    period_end: date
    frequency: str                    # 'Y', 'M', 'H'
    value_usd: Decimal | None
    reference_period: str
    net_weight_kg: Decimal | None = None
    locator: dict[str, Any] = field(default_factory=dict)     # a "quote" here becomes evidence
    dimensions: dict[str, Any] = field(default_factory=dict)  # part of the grain, e.g. {"ytd_months": 11}
    is_preliminary: bool = False
    quantity: Decimal | None = None       # a quantity that is not a weight, such as a number of cars
    quantity_unit: str | None = None      # ref.units code, e.g. "COUNT"


@dataclass
class LoadResult:
    new: int = 0
    revised: int = 0
    unchanged: int = 0
    retired: int = 0                  # no longer in a source that lists everything it has
    skipped: list[dict[str, Any]] = field(default_factory=list)         # codes not in ref.*: reported, not guessed
    revision_jumps: list[dict[str, Any]] = field(default_factory=list)  # old and new value of each revised row

    @property
    def written(self) -> int:
        return self.new + self.revised
