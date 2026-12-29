"""What a question costs, and what a month of questions saves. Money is Decimal."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

MONTHS = 12


@dataclass(frozen=True)
class Price:
    """USD for a million tokens."""
    model: str
    read: Decimal
    written: Decimal

    def of(self, tokens: tuple[int, int]) -> Decimal:
        return (tokens[0] * self.read + tokens[1] * self.written) / 1_000_000


@dataclass(frozen=True)
class Workload:
    questions_per_month: int
    minutes_by_hand: Decimal
    minutes_to_review: Decimal
    share_usable: Decimal             # answers good enough to use; the others are still looked up by hand
    hourly_cost_usd: Decimal
    server_usd: Decimal
    build_usd: Decimal


@dataclass(frozen=True)
class Business:
    benefit_usd: Decimal              # a month: hours no longer spent, less the time to review every answer
    running_usd: Decimal              # a month: models and server
    first_year_roi: Decimal           # (benefit - running - building) / (running + building)
    break_even_minutes: Decimal       # by hand, for one question, at which the first year pays for itself


def business(work: Workload, usd_per_question: Decimal) -> Business:
    hourly = work.hourly_cost_usd / 60
    review = work.questions_per_month * work.minutes_to_review * hourly
    benefit = work.questions_per_month * work.share_usable * work.minutes_by_hand * hourly - review
    running = work.questions_per_month * usd_per_question + work.server_usd
    spent = running * MONTHS + work.build_usd
    needed = spent / MONTHS + review
    return Business(benefit, running, (benefit * MONTHS - spent) / spent,
                    needed / (work.questions_per_month * work.share_usable * hourly))
