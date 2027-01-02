"""Exports or imports of one commodity group in a period, alone or against another year, in checked statements.

Growth is only for the same months, from one source: when the later year is not over, its latest year-to-date
figures stand against the same months of the other year."""
from __future__ import annotations

from dataclasses import replace

from mi.agents.evidence.domain.claims import Claim, unbacked, write
from mi.agents.evidence.domain.facts import Fact, change, difference, share, unit_price
from mi.agents.figures.application.trade_figures import (
    Answer,
    Figures,
    asked_for,
    citations,
    figures_of,
    notes_on,
    nothing_for,
    subject,
)
from mi.agents.figures.domain.trade_question import ALL_GOODS, WORLD, Owner, TradeQuestion
from mi.harness.application.ports import GatewayTools

OWNERS: dict[Owner, str] = {"fdi": "khu vực FDI", "domestic": "khu vực trong nước"}


def compare_trade(gateway: GatewayTools, question: TradeQuestion) -> Answer:
    rows = figures_of(gateway, question, question.year)
    new = asked_for(rows, question.months, question.month)
    if new is None:
        return nothing_for(question)
    old_rows = figures_of(gateway, question, question.against) if question.against else []
    months = 12 if question.against_whole_year else new.period.months
    old = asked_for(old_rows, months, question.month)
    notes, written = notes_on(question, new, old), _claims(question, new, old)
    if not question.owners:                            # otherwise the whole is only there to compare with
        written = [replace(c, part=f"{subject(question)} {new.period}") for c in written]
    by_owner = _owner_claims(question, (rows, new), (old_rows, old))
    written += by_owner
    if question.owners and not by_owner:
        notes.append("Không có số theo khu vực FDI và trong nước cho phần này; dữ liệu chỉ có ở mức cả nước.")
    if question.share and (part := _share_claim(gateway, question, new)):
        written.append(part)
    if question.against_whole_year and old:
        notes.append(f"Đây là {new.period.months} tháng so với 12 tháng, không phải tốc độ tăng so với cùng kỳ.")
    claims = [c for c in written if not unbacked(c)]
    if len(claims) < len(written):
        notes.append(f"Đã bỏ {len(written) - len(claims)} ý có số không khớp với nguồn.")
    partial = bool(question.against and old is None or question.owners and not by_owner)
    return Answer(claims, notes, citations(gateway, claims), partial=partial)


def _claims(q: TradeQuestion, new: Figures, old: Figures | None) -> list[Claim]:
    """Value, then weight and average price or pieces where there are any. Each names its subject, to be read alone."""
    names = (q.commodity_name.lower(),)
    if q.against_whole_year and old:
        return [_against_whole_year(f"Trị giá {subject(q)}", new.value, old.value, names)]
    figures = [("Trị giá", new.value, old and old.value)]
    if new.weight and (old is None or old.weight):
        figures += [("Lượng", new.weight, old and old.weight),
                    ("Giá bình quân", unit_price(new.value, new.weight), old and unit_price(old.value, old.weight))]
    if new.pieces and (old is None or old.pieces):
        figures.append(("Số lượng", new.pieces, old and old.pieces))
    return [_statement(f"{name} {subject(q)}", now, before, names) for name, now, before in figures]


def _statement(what: str, new: Fact, old: Fact | None, names: tuple[str, ...]) -> Claim:
    if old is None:
        return Claim(f"{what} {new.periods[0]}: {write(new)}.", (new,), names)
    growth = change(new, old)
    return Claim(f"{what} {new.periods[0]}: {write(new)}, {way(growth)} {write(growth)} so với {write(old)} của "
                 f"{old.periods[0]}.", (new, old, growth), names)


def way(growth: Fact) -> str:
    return "tăng" if growth.value >= 0 else "giảm"


def _against_whole_year(what: str, new: Fact, old: Fact, names: tuple[str, ...]) -> Claim:
    gap = difference(new, old)
    side = "đã vượt cả" if gap.value >= 0 else "chưa bằng cả"
    more = "cao hơn" if gap.value >= 0 else "thấp hơn"
    return Claim(f"{what} {new.periods[0]} {side} {old.periods[0]}: {write(new)} so với {write(old)}, {more} "
                 f"{write(gap)}.", (new, old, gap), names)


def _owner_claims(q: TradeQuestion, now: tuple[list[Figures], Figures],
                  before: tuple[list[Figures], Figures | None]) -> list[Claim]:
    claims = []
    for owner in q.owners:
        if (new := _of_owner(owner, *now)) is None:
            continue
        old = _of_owner(owner, *before) if before[1] else None
        what = f"Trị giá {subject(q)} của {OWNERS[owner]}"
        claim = _statement(what, new, old, (q.commodity_name.lower(),))
        part = share(new, now[1].value)
        text = f"{claim.text[:-1]}; chiếm {write(part)} cả nước."
        claims.append(replace(claim, text=text, facts=(*claim.facts, part),
                              part=f"{subject(q)} của {OWNERS[owner]} {new.periods[0]}"))
    return claims


def _of_owner(owner: Owner, rows: list[Figures], whole: Figures) -> Fact | None:
    """The tables give the foreign-invested part; the domestic one is the rest."""
    fdi = next((f.value for f in rows if f.owner == "fdi" and f.period == whole.period), None)
    return fdi if fdi is None or owner == "fdi" else difference(whole.value, fdi)


def _share_claim(gateway: GatewayTools, q: TradeQuestion, new: Figures) -> Claim | None:
    """A market's part of the commodity's trade with the world, or a commodity's part of all goods."""
    if q.partner != WORLD[0]:
        whole = replace(q, partner=WORLD[0], partner_name=WORLD[1])
    elif q.commodity != ALL_GOODS[0]:
        whole = replace(q, commodity=ALL_GOODS[0], commodity_name=ALL_GOODS[1])
    else:
        return None
    total = asked_for(figures_of(gateway, whole, q.year), new.period.months, q.month)
    if total is None:
        return None
    part = share(new.value, total.value)
    text = f"Trị giá {subject(q)} {new.period} chiếm {write(part)} của {subject(whole)} ({write(total.value)})."
    return Claim(text, (new.value, total.value, part), (q.commodity_name.lower(), whole.commodity_name.lower()),
                 part=f"tỷ trọng của {subject(q)} {new.period}")
