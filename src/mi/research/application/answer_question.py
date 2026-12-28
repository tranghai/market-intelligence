"""The steps between a model and an answer: what a model may ask for, and what of its text may be shown."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from mi.research.application.compare_trade import Answer, compare_trade
from mi.research.application.ports import GatewayTools, QuestionModel
from mi.research.domain.claims import Claim, Sentence, causes, unbacked
from mi.research.domain.trade_question import ALL_GOODS, WORLD, PlanRejected, TradeQuestion, trade_questions


@dataclass(frozen=True)
class Reply:
    lines: list[str]
    notes: list[str]
    sources: list[str]


def plan_trade(gateway: GatewayTools, model: QuestionModel, question: str, today: date) -> list[TradeQuestion]:
    """What to read for the question. Raises PlanRejected when the data cannot answer it."""
    codes = gateway.call("find_codes", text=question)
    goods = {c["code"]: c["name"] for c in codes["commodities"]} or dict([ALL_GOODS])
    markets = dict([WORLD]) | {c["code"]: c["name"] for c in codes["partners"]}
    plan = model.plan_trade(question, goods, markets, today)
    if plan is None:
        raise PlanRejected("Câu này cần loại số liệu hoặc phép tính mà hệ thống chưa có. Hiện trả lời được trị giá, "
                           "lượng và giá bình quân theo mặt hàng, thị trường, cộng dồn từ đầu năm, và so cùng kỳ.")
    return trade_questions(plan, goods, markets, today.year)


def read_trade(gateway: GatewayTools, questions: list[TradeQuestion]) -> Answer:
    answers = [compare_trade(gateway, q) for q in questions]
    return Answer([c for a in answers for c in a.claims], list(dict.fromkeys(n for a in answers for n in a.notes)),
                  list(dict.fromkeys(s for a in answers for s in a.sources)))


def problems(draft: list[Sentence], claims: list[Claim]) -> list[str]:
    """Why the draft may not be shown, in words the model can act on; empty when it may."""
    found = [] if draft else ["Bài viết không có câu nào."]
    for sentence in draft:
        used = [claims[n - 1] for n in sentence.claims if 1 <= n <= len(claims)]
        if not used or len(used) < len(sentence.claims):
            found.append(f"Câu “{sentence.text}” không trỏ tới đúng số thứ tự của ý đã cho.")
            continue
        facts = tuple(f for c in used for f in c.facts)
        names = tuple(n for c in used for n in c.names)
        if wrong := unbacked(Claim(sentence.text, facts, names)):
            found.append(f"Câu “{sentence.text}” có số không khớp với ý nó trỏ tới: {', '.join(wrong)}.")
        if why := causes(sentence.text):
            found.append(f"Câu “{sentence.text}” nêu nguyên nhân mà các ý không có: {', '.join(why)}.")
    return found
