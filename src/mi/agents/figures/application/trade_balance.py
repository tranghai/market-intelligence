"""Exports less imports of the same goods, market and months, once both are read."""
from __future__ import annotations

from mi.agents.evidence.domain.claims import Claim, write
from mi.agents.evidence.domain.facts import Fact, difference
from mi.agents.figures.application.trade_figures import Answer
from mi.agents.figures.domain.trade_question import WORLD, TradeQuestion

VALUATION = "Trị giá xuất khẩu tính theo giá FOB, nhập khẩu theo giá CIF."


def balance(exports: TradeQuestion, sold: Answer, bought: Answer) -> Answer:
    """One statement, with the year before when both flows have it. Each answer gives the value first."""
    if not (sold.claims and bought.claims):
        return Answer([], [], [], partial=True)
    pairs = [(x, m) for x, m in zip(_values(sold), _values(bought), strict=False) if x.periods == m.periods]
    if not pairs:
        return Answer([], ["Số xuất khẩu và nhập khẩu mới nhất khác kỳ nên không tính cán cân."], [], partial=True)
    gaps = [difference(x, m) for x, m in pairs]
    goods = exports.commodity_name.lower()
    said = [f"{gap.periods[0]} {'xuất siêu' if gap.value >= 0 else 'nhập siêu'} {write(gap)}" for gap in gaps]
    market = "" if exports.partner == WORLD[0] else f" với {exports.partner_name}"
    text = f"Cán cân thương mại {goods}{market}: {', '.join(said)}."
    return Answer([Claim(text, tuple(gaps), (goods,))], [VALUATION], [], is_list=True)


def _values(answer: Answer) -> list[Fact]:
    """The value asked about, then that of the year before."""
    return [f for f in answer.claims[0].facts if f.unit == "USD"][:2]
