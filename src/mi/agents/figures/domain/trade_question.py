"""What a question about trade asks for, once its words are codes, and which plans of a model are accepted."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Literal

ALL_GOODS = ("TOTAL", "Tất cả hàng hóa")
WORLD = ("WLD", "Thế giới")
OTHER_GOODS = "OTHER_GOODS"           # what is left over: another content whenever Customs changes its groups
MAX_QUESTIONS = 3                     # each costs up to four tool calls
MAX_LISTED = 15
LISTED = 5                            # when the question names no number

Owner = Literal["fdi", "domestic"]
_OWNER_WORDS: dict[Owner, str] = {"fdi": r"\bFDI\b|vốn đầu tư nước ngoài",
                                "domestic": r"(?:khu vực|doanh nghiệp) trong nước"}
# "Xuất khẩu, nhập khẩu và cán cân": a model can name one flow only.
_BOTH_FLOWS = re.compile(r"xuất(?: khẩu)?(?:\s*[,/-]\s*|\s+(?:và|hay|với)\s+|\s+)nhập khẩu|cán cân|(?:xuất|nhập) siêu"
                         r"|(?:thâm hụt|thặng dư) thương mại", re.I)
Order = Literal["value", "growth", "fall"]

Missing = Literal["nothing", "province", "company", "half_month", "quarter", "partner_report", "forecast", "not_listed",
                  "other"]
_MISSING: dict[Missing, str] = {
    "province": "số theo tỉnh", "company": "số của từng công ty", "half_month": "số theo nửa tháng",
    "quarter": "số theo quý", "partner_report": "số do nước khác công bố", "forecast": "dự báo",
    "not_listed": "mặt hàng hoặc nước này", "other": "loại số liệu hoặc phép tính này"}
# What a question must say for these to be the reason; otherwise the model took a year that is not over for a forecast.
_SAID: dict[Missing, str] = {
    "half_month": r"kỳ [12]\b|nửa (?:đầu|cuối) tháng|\b(?:1|16)\s*(?:đến|tới|-)\s*(?:15|28|29|30|31)\b",
    "quarter": r"\bquý\b", "forecast": r"dự (?:báo|kiến|đoán)|triển vọng"}


class PlanRejected(ValueError):
    """The plan does not follow from the question; the message is for the person who asked."""


class NotLoaded(PlanRejected):
    """The question is clear, but asks for figures the data does not have."""


@dataclass(frozen=True)
class TradeQuestion:
    commodity: str                    # code and name of the group, as find_codes gives them
    commodity_name: str
    partner: str
    partner_name: str
    flow: str                         # X exports, M imports
    year: int
    against: int | None = None        # the year to compare with
    months: int | None = None         # the first months of the year; None: as many as there are figures for
    month: int | None = None          # one month alone, instead of the first months
    against_whole_year: bool = False  # set the first months against all of the other year
    owners: tuple[Owner, ...] = ()    # also the part of foreign-invested or of domestic companies
    share: bool = False               # also the part of the world, or of all goods


@dataclass(frozen=True)
class Ranking:
    of: Literal["markets", "goods"]
    whole: TradeQuestion              # what the listed markets or goods are parts of
    order: Order                      # fall: only those that fell, the largest amount first
    top: int
    among: int | None                 # growth and fall: look only at that many of the largest


@dataclass(frozen=True)
class TradePlan:
    """What a model read in a question. Nothing in it is trusted before trade_questions."""
    flow: str                         # X exports, M imports, XM both
    commodities: tuple[str, ...]
    partners: tuple[str, ...]
    year: int
    against: int | None = None
    months: int | None = None
    month: int | None = None
    against_whole_year: bool = False
    owners: tuple[Owner, ...] = ()
    share: bool = False
    rank: Literal["none", "markets", "goods"] = "none"
    order: Order = "value"
    top: int | None = None
    among: int | None = None
    missing: Missing = "nothing"      # what the question needs and the data does not have


def missing_figures(plan: TradePlan, question: str, this_year: int) -> str | None:
    """What the data does not have for the question, in words; None when it can be answered."""
    said = _SAID.get(plan.missing)
    if plan.missing == "nothing" or said and plan.year <= this_year and not re.search(said, question, re.I):
        return None
    return _MISSING[plan.missing]


def trade_questions(plan: TradePlan, commodities: Mapping[str, str], partners: Mapping[str, str],
                    this_year: int) -> list[TradeQuestion | Ranking]:
    """One question for each commodity, market and period of the plan. commodities and partners: code to name of what
    the plan may choose from. A plan with any other code, or without any of the countries offered, is refused."""
    _check_codes(plan, commodities, partners)
    _check_years(plan, this_year)
    pairs = [(c, p) for c in dict.fromkeys(plan.commodities) for p in dict.fromkeys(plan.partners)]
    months = None if plan.months == 12 else plan.months      # a year that is not over: its latest months, and a note
    spans = [(None, plan.month)] * bool(plan.month) + [(months, None)] * bool(plan.months or not plan.month)
    if len(pairs) * len(spans) > MAX_QUESTIONS:
        raise PlanRejected(f"Mỗi lần chỉ trả lời được tối đa {MAX_QUESTIONS} cặp mặt hàng và thị trường.")
    asked = [TradeQuestion(c, commodities[c], p, partners[p], flow, plan.year, plan.against, first, month,
                           plan.against_whole_year and plan.against is not None, plan.owners,
                           plan.share and (p != WORLD[0] or len(partners) == 1))
             for c, p in pairs for first, month in spans for flow in plan.flow]
    return asked if plan.rank == "none" else _rankings(plan, asked)


def with_period_of(plan: TradePlan, question: str) -> TradePlan:
    months, month = month_or_first_months(plan.months, plan.month, question)
    return replace(plan, months=months, month=month)


def month_or_first_months(months: int | None, month: int | None, question: str) -> tuple[int | None, int | None]:
    """ "3 tháng" and "tháng 3" are easily taken for each other. The words of the question decide."""
    def says(pattern: str, number: int | None) -> bool:
        return number is not None and re.search(pattern.replace("{}", str(number)), question, re.I) is not None

    alone = r"(?<!\d )(?<!đến )(?<!hết )tháng\s+0?{}(?!\d)"
    first = r"(?<!\d){}\s+tháng(?!\s+\d)|(?:đến|hết)\s+tháng\s+0?{}(?!\d)"
    if says(first, month) and not says(alone, month):
        return month, None
    if says(alone, months) and not says(first, months):
        return None, months
    return months, month


def with_owners_of(plan: TradePlan, question: str) -> TradePlan:
    """The foreign-invested or domestic part, when the question names it and the model left it out."""
    named = [owner for owner, words in _OWNER_WORDS.items() if re.search(words, question, re.I)]
    return replace(plan, owners=tuple(dict.fromkeys([*plan.owners, *named])))


def with_flows_of(plan: TradePlan, question: str) -> TradePlan:
    """Both flows, when the question names both or what lies between them. A list keeps the flow it was asked for."""
    return replace(plan, flow="XM") if plan.rank == "none" and _BOTH_FLOWS.search(question) else plan


def _check_codes(plan: TradePlan, commodities: Mapping[str, str], partners: Mapping[str, str]) -> None:
    named = set(partners) - {WORLD[0]}
    if not plan.commodities or not set(plan.commodities) <= set(commodities):
        raise PlanRejected("Không xác định được mặt hàng trong câu hỏi.")
    if not set(plan.partners) <= set(partners) or not set(plan.partners) & (named or {WORLD[0]}):
        raise PlanRejected("Không xác định được thị trường trong câu hỏi.")
    if OTHER_GOODS in plan.commodities and plan.against is not None:
        raise PlanRejected("Không so được nhóm Hàng hóa khác giữa hai năm: đây là phần còn lại sau khi chia nhóm, và "
                           "Hải quan đổi cách chia nhóm giữa các năm, nên tăng hay giảm không nói lên nhu cầu.")


def _check_years(plan: TradePlan, this_year: int) -> None:
    if not 2000 <= plan.year <= this_year or not all(1 <= (m or 1) <= 12 for m in (plan.months, plan.month)):
        raise PlanRejected("Không xác định được kỳ số liệu trong câu hỏi.")
    if plan.against is not None and not 2000 <= plan.against < plan.year:
        raise PlanRejected("Không xác định được năm để so sánh trong câu hỏi.")


def _rankings(plan: TradePlan, asked: list[TradeQuestion]) -> list[TradeQuestion | Ranking]:
    """The lists, and with owners also the figures of the whole, which are the only ones split by owner."""
    against = plan.against or (plan.year - 1 if plan.order != "value" else None)
    top = min(plan.top or (MAX_LISTED if plan.order == "fall" else LISTED), MAX_LISTED)
    lists: list[TradeQuestion | Ranking] = []
    for q in asked:
        whole = replace(q, against=against, owners=(), share=False, against_whole_year=False)
        whole = (replace(whole, partner=WORLD[0], partner_name=WORLD[1]) if plan.rank == "markets"
                 else replace(whole, commodity=ALL_GOODS[0], commodity_name=ALL_GOODS[1]))
        lists.append(Ranking(plan.rank, whole, plan.order, max(top, 1), plan.among))
    return list(dict.fromkeys(lists)) + ([replace(asked[0], share=False)] if plan.owners else [])
