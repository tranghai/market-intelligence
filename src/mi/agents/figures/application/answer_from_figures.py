"""The steps between a model and an answer in figures: what a model may ask for, and what of its text may be shown."""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from mi.agents.evidence.domain.claims import Claim, Sentence, causes, unbacked
from mi.agents.figures.application.compare_trade import compare_trade
from mi.agents.figures.application.ports import FiguresModel
from mi.agents.figures.application.rank_trade import rank_trade
from mi.agents.figures.application.sector_figures import HOME
from mi.agents.figures.application.trade_balance import balance
from mi.agents.figures.application.trade_figures import Answer
from mi.agents.figures.domain.plain_question import plain_plan
from mi.agents.figures.domain.sector_question import Indicator, SectorPlan, SectorQuestion, sector_question
from mi.agents.figures.domain.trade_question import (
    ALL_GOODS,
    WORLD,
    NotLoaded,
    Ranking,
    TradeQuestion,
    missing_figures,
    trade_questions,
    with_flows_of,
    with_owners_of,
    with_period_of,
)
from mi.harness.application.agent import Task
from mi.harness.application.ports import GatewayTools

_LACKING = re.compile(r"(?:không|chưa) (?:cung cấp|có (?:số|dữ liệu|thông tin))|thiếu (?:số|dữ liệu)", re.I)
_AMOUNT = re.compile(r"\d+(?:[.,]\d+)*\s*(?:%|tỷ|triệu|nghìn|USD|tấn|chiếc)", re.I)


def plan_trade(gateway: GatewayTools, model: FiguresModel, task: Task) -> list[TradeQuestion | Ranking]:
    """What to read for the question. Raises PlanRejected when the data cannot answer it.
    The part about figures is used if it has the same goods and markets as the question."""
    question = task.question
    codes = gateway.call("find_codes", text=question)
    if task.part != question and _codes(gateway.call("find_codes", text=task.part)) == _codes(codes):
        question = task.part
    goods = {c["code"]: c["name"] for c in codes["commodities"]} or dict([ALL_GOODS])
    markets = dict([WORLD]) | {c["code"]: c["name"] for c in codes["partners"]}
    plan = model.plan_trade(question, goods, markets, task.today)
    missing = missing_figures(plan, question, task.today.year)
    if missing and (plain := plain_plan(question, _matched(codes["commodities"]), _matched(codes["partners"]),
                                        task.today.year)):
        plan, missing = plain, None                    # the model saw a gap where there is none
    if missing:
        raise NotLoaded(f"Hệ thống chưa có {missing}. Hiện trả lời được trị giá, lượng, giá bình quân, xếp hạng và tỷ "
                        "trọng theo mặt hàng, thị trường, cho một tháng hay cộng dồn từ đầu năm, so cùng kỳ, và phần "
                        "của khu vực FDI.")
    for as_worded in (with_period_of, with_owners_of, with_flows_of):
        plan = as_worded(plan, question)
    return trade_questions(plan, goods, markets, task.today.year)


def about(task: Task, labels: list[str]) -> str:
    """The question about these industries alone; all of it when it was not split, or a number got lost on the way."""
    parts = [question_about_figures(task.part, task.labels.get(label, "")) for label in labels]
    return task.part if task.part in parts else "\n".join(parts)


def plan_sectors(gateway: GatewayTools, model: FiguresModel, task: Task, sectors: list[str]) -> SectorQuestion:
    """As plan_trade, for industries whose figures are indicators."""
    question = about(task, sectors)
    rows = gateway.call("find_indicators", sectors=sectors)
    offered = {r["code"]: Indicator(r["code"], r["name"], r["unit"], r["unit_name"], r["definition"] or "",
                                    tuple(r["sectors"]), tuple(r["geos"]), r["growth"]) for r in rows}
    plan = model.plan_sectors(question, offered, task.today) if offered else SectorPlan(())
    named = gateway.call("find_codes", text=question)["partners"]
    countries = {HOME: "Việt Nam"} | {c["code"]: c["name"] for c in named}
    return sector_question(plan, offered, countries, question, task.today.year)


def question_about_figures(question: str, proposed: str) -> str:
    """The part of the question that a model picked out as its part about figures, if it has the same numbers."""
    return proposed if proposed.strip() and _numbers(proposed) == _numbers(question) else question


def _numbers(question: str) -> set[str]:
    return set(re.findall(r"\d+", question))


def _matched(codes: list[dict[str, Any]]) -> dict[str, str]:
    return {c["code"]: c["matched"] for c in codes}


def _codes(found: dict[str, list[dict[str, Any]]]) -> dict[str, set[str]]:
    return {kind: {c["code"] for c in codes} for kind, codes in found.items()}


def read_trade(gateway: GatewayTools, questions: list[TradeQuestion | Ranking]) -> Answer:
    read = {q: _ranked(gateway, q) if isinstance(q, Ranking) else compare_trade(gateway, q) for q in questions}
    balances = [balance(q, read[q], read[imports]) for q in questions
                if isinstance(q, TradeQuestion) and q.flow == "X" and (imports := replace(q, flow="M")) in read]
    return joined([*read.values(), *balances])


def joined(answers: list[Answer]) -> Answer:
    return Answer([c for a in answers for c in a.claims], list(dict.fromkeys(n for a in answers for n in a.notes)),
                  list(dict.fromkeys(s for a in answers for s in a.sources)),
                  any(a.is_list for a in answers), any(a.partial for a in answers))


def _ranked(gateway: GatewayTools, ranking: Ranking) -> Answer:
    """ "Thị trường nhập khẩu cà phê của Việt Nam" can also mean the countries that buy it from Viet Nam. When there are
    no imports of these goods, they are listed and a note says so."""
    answer = rank_trade(gateway, ranking)
    if answer.claims or ranking.of != "markets" or ranking.whole.flow != "M":
        return answer
    buyers = rank_trade(gateway, replace(ranking, whole=replace(ranking.whole, flow="X")))
    goods = ranking.whole.commodity_name.lower()
    note = f"Dữ liệu không có số nhập khẩu {goods} theo thị trường; đây là các nước mua {goods} của Việt Nam."
    return replace(buyers, notes=[note, *buyers.notes]) if buyers.claims else answer


def problems(draft: list[Sentence], claims: list[Claim]) -> list[str]:
    """Why the draft may not be shown, in words the model can act on; empty when it may."""
    found = [] if draft else ["Bài viết không có câu nào."]
    if draft and claims and not any(_AMOUNT.search(s.text) for s in draft):
        found.append("Bài viết chưa nêu trị giá, lượng hay tỷ lệ nào của các ý.")
    for sentence in draft:
        used = [claims[n - 1] for n in sentence.claims if 1 <= n <= len(claims)]
        if not used or len(used) < len(sentence.claims):
            found.append(f"Câu “{sentence.text}” không trỏ tới đúng số thứ tự của ý đã cho.")
            continue
        facts = tuple(f for c in used for f in c.facts)
        names = tuple(n for c in used for n in c.names)
        if wrong := unbacked(Claim(sentence.text, facts, names)):
            found.append(f"Câu “{sentence.text}” có số không khớp với ý nó trỏ tới: {', '.join(wrong)}.")
        if _LACKING.search(sentence.text):
            found.append(f"Câu “{sentence.text}” nói là thiếu số liệu. Hệ thống tự ghi phần thiếu; hãy viết từ các ý.")
        if why := causes(sentence.text):
            found.append(f"Câu “{sentence.text}” nêu nguyên nhân mà các ý không có: {', '.join(why)}.")
    return found + [f"Bài viết bỏ sót phần được hỏi: {part}." for part in _left_out(draft, claims)]


def _left_out(draft: list[Sentence], claims: list[Claim]) -> list[str]:
    """The parts of the question whose claims are there, and of which no sentence gives an amount."""
    told = {claim.part for sentence in draft for n, claim in enumerate(claims, 1)
            if n in sentence.claims and any(amount in sentence.text for amount in _AMOUNT.findall(claim.text))}
    return [part for part in dict.fromkeys(c.part for c in claims if c.part) if part not in told]
