"""The largest markets or groups of goods, those that grew most, or those that fell, as a checked list."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date

from mi.agents.evidence.domain.claims import Claim, unbacked, write
from mi.agents.evidence.domain.facts import Fact, Period, change, difference, share
from mi.agents.figures.application.compare_trade import way
from mi.agents.figures.application.trade_figures import (
    FLOWS,
    Answer,
    Figures,
    asked_for,
    citations,
    figures_of,
    notes_on,
    nothing_for,
    parts_of,
    subject,
    with_market,
)
from mi.agents.figures.domain.trade_question import OTHER_GOODS, Ranking
from mi.harness.application.ports import GatewayTools

SMALL_USD = 10**7                     # growth from less than this says little
KINDS = {"markets": "thị trường", "goods": "nhóm hàng"}


@dataclass(frozen=True)
class _Entry:
    name: str
    new: Figures
    old: Figures | None

    @property
    def growth(self) -> Fact | None:
        return change(self.new.value, self.old.value) if self.old else None


def rank_trade(gateway: GatewayTools, ranking: Ranking) -> Answer:
    q = ranking.whole
    whole = asked_for(figures_of(gateway, q, q.year), q.months, q.month)
    entries = _entries(gateway, ranking, whole.period) if whole else []
    if whole is None or not entries:
        return nothing_for(q)
    compared = next((e.old for e in entries if e.old), None)
    if ranking.order != "value" and compared is None:
        return Answer([], notes_on(q, whole, None), [])
    chosen = _chosen(ranking, entries)
    heading = Claim(_heading(ranking, entries, len(chosen), whole.period), ())
    written = [_item(ranking, e, whole) for e in chosen]
    notes = notes_on(q, whole, compared if q.against else None)
    if small := [e.name for e in chosen if e.old and e.old.value.value < SMALL_USD]:
        notes.append(f"Tỷ lệ của {', '.join(small)} tính trên trị giá rất nhỏ (dưới 10 triệu USD).")
    items = [c for c in written if not unbacked(c)]
    if len(items) < len(written):
        notes.append(f"Đã bỏ {len(written) - len(items)} dòng có số không khớp với nguồn.")
    return Answer([heading, *items], notes, citations(gateway, items), is_list=True)


def _entries(gateway: GatewayTools, ranking: Ranking, period: Period) -> list[_Entry]:
    """Largest first. A group that is counted in another one is left out, and so is what is left over."""
    q, markets = ranking.whole, ranking.of == "markets"

    def key(f: Figures) -> str:
        return f.partner if markets else f.commodity

    new = parts_of(gateway, q, period, markets=markets)
    if not markets:
        groups = {f.commodity for f in new}
        new = [f for f in new if f.commodity_parent not in groups and f.commodity != OTHER_GOODS]
    earlier = Period(period.start.replace(year=q.against), _same_end(period, q.against)) if q.against else None
    old = {key(f): f for f in parts_of(gateway, q, earlier, markets=markets)} if earlier else {}
    return [_Entry(f.partner_name if markets else f.commodity_name, f, old.get(key(f)))
            for f in sorted(new, key=lambda f: f.value.value, reverse=True)]


def _same_end(period: Period, year: int) -> date:
    return date(year, period.end.month, monthrange(year, period.end.month)[1])


def _chosen(ranking: Ranking, entries: list[_Entry]) -> list[_Entry]:
    among = entries[:ranking.among] if ranking.order != "value" else entries
    if ranking.order == "growth":
        among = sorted((e for e in among if e.old), key=lambda e: e.growth.value, reverse=True)
    if ranking.order == "fall":
        among = sorted(_fallen(among), key=lambda e: difference(e.new.value, e.old.value).value)
    return among[:ranking.top]


def _fallen(entries: list[_Entry]) -> list[_Entry]:
    return [e for e in entries if e.old and e.new.value.value < e.old.value.value]


def _heading(ranking: Ranking, entries: list[_Entry], listed: int, period: Period) -> str:
    kind, q = KINDS[ranking.of], ranking.whole
    trade = subject(q) if ranking.of == "markets" else f"{FLOWS[q.flow]}{with_market(q)}"
    if ranking.order == "value":
        return f"{listed} {kind} {trade} lớn nhất {period}, từ lớn đến nhỏ:"
    if ranking.order == "growth":
        among = f"trong {ranking.among} {kind} lớn nhất" if ranking.among else f"trong mọi {kind}"
        return f"{kind.capitalize()} {trade} {period} theo tốc độ tăng so với cùng kỳ, từ cao xuống thấp, {among}:"
    both = [e for e in entries[:ranking.among] if e.old]
    return (f"{len(_fallen(both))} trong {len(both)} {kind} {trade} có số cả hai kỳ giảm trong {period} so với cùng kỳ "
            f"{q.against}. {listed} {kind} giảm nhiều nhất theo số tiền:")


def _item(ranking: Ranking, e: _Entry, whole: Figures) -> Claim:
    new, part = e.new, share(e.new.value, whole.value)
    text, facts = f"- {e.name}: {write(new.value)}", [new.value, part]
    if ranking.of == "markets" and new.weight:
        text, facts = f"{text} ({write(new.weight)})", [*facts, new.weight]
    if ranking.order != "fall":
        text += f", chiếm {write(part)}"
    if e.old and e.growth:
        text += f", {way(e.growth)} {write(e.growth)} so với {write(e.old.value)}"
        facts += [e.growth, e.old.value]
    return Claim(f"{text}.", tuple(facts), (e.name,))
