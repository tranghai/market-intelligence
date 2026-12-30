"""From a question about rules of origin to statements that can be found in the texts they name.

Code makes the first search and says what the register knows; a model decides whether to search again, and writes."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from mi.research.application.checked_draft import checked_draft, evidence_of, numbered
from mi.research.application.ports import DocumentSpecialist, GatewayTools
from mi.research.application.reply import Reply
from mi.research.domain.passages import (
    Passage,
    agreements_without_text,
    describe_status,
    documents_named,
    names_in,
    replaced_annexes,
    searches_beside,
    with_full_numbers,
)
from mi.shared.domain.legal import agreements_in

MAX_SOURCES = 5
BESIDE = 2                            # passages for each search besides the question


class Reading:
    """The passages found for one question, numbered from 1 in the order they were found."""

    def __init__(self, gateway: GatewayTools, question: str, markets: list[str]):
        self._gateway, self._markets = gateway, markets
        # A text the question names is found even when it is no longer in force, to say so.
        self._with_expired = bool(documents_named(question))
        self.passages: list[Passage] = []

    def search(self, query: str, agreement: str | None = None, as_of: date | None = None, k: int | None = None) -> str:
        """The passages for the query, as text for a model."""
        hits = self._gateway.call("search_documents", query=with_full_numbers(query), agreement=agreement,
                                  k=k or max(5, 2 * len(agreements_in(query))), as_of=as_of and as_of.isoformat(),
                                  include_expired=self._with_expired, markets=self._markets)
        found = [_passage(h) for h in hits if h["text"]]
        known = {p.evidence_id for p in self.passages}
        self.passages += [p for p in found if p.evidence_id not in known]
        shown = {p.evidence_id for p in found}
        return numbered(self.passages, [p for p in self.passages if p.evidence_id in shown])

    def search_beside(self, question: str) -> None:
        """Also what the question does not lead to, and which annexes of the texts found have been replaced."""
        amended = {p.doc_number: " ".join(agreements_in(p.title)) for p in self.passages if p.amended_by}
        replaced = [f"Bãi bỏ, thay thế phụ lục ban hành kèm theo Thông tư số {n} {a}" for n, a in amended.items()]
        for query in [*searches_beside(question), *replaced]:
            self.search(query, k=BESIDE)


def question_about_texts(question: str, proposed: str) -> str:
    """The part of the question that a model picked out for the search, if it names what the question names."""
    return proposed if proposed.strip() and names_in(proposed) == names_in(question) else question


def answer_from_documents(gateway: GatewayTools, specialist: DocumentSpecialist, question: str, today: date,
                          part: str = "") -> Reply:
    """part: what a model picked out of the question as its part about texts. The whole question gives the markets."""
    markets = [p["code"] for p in gateway.call("find_codes", text=question)["partners"]]
    question = question_about_texts(question, part)
    reading = Reading(gateway, question, markets)
    reading.search(question)
    if missing := agreements_without_text(question, reading.passages):
        return Reply([], [f"Hệ thống chưa có văn bản về {', '.join(missing)}."], [], not_loaded=True)
    reading.search_beside(question)
    specialist.search_more(question, today, numbered(reading.passages), reading.search)
    draft, rejected = checked_draft(specialist.write, question, reading.passages, given=question)
    if not draft and not rejected:                     # the model says the passages do not answer the question
        read = len(reading.passages)
        specialist.search_more(question, today, numbered(reading.passages), reading.search, not_enough=True)
        if len(reading.passages) > read:
            draft, rejected = checked_draft(specialist.write, question, reading.passages, given=question)
    used = [reading.passages[n] for n in dict.fromkeys(n - 1 for s in draft for n in s.claims)]
    asked_about = [p for p in reading.passages if p.doc_number in documents_named(question)]
    notes = [line for p in [*asked_about, *(used or reading.passages)] if (line := describe_status(p))]
    notes += [why[0].upper() + why[1:] for s in draft for why in replaced_annexes(s.text, reading.passages)]
    if not draft:
        notes.insert(0, "Các đoạn văn bản tìm được không đủ để trả lời câu hỏi này. Văn bản liên quan:")
    sources = [gateway.call("get_evidence", evidence_id=p.evidence_id)["citation"] for p in used[:MAX_SOURCES]]
    return Reply([s.text for s in draft], list(dict.fromkeys(notes)), list(dict.fromkeys(sources)), rejected,
                 not_loaded=not draft and not rejected, evidence=evidence_of(draft, reading.passages))


def _passage(hit: dict[str, Any]) -> Passage:
    def day(name: str) -> date | None:
        return date.fromisoformat(str(hit[name])[:10]) if hit[name] else None
    return Passage(hit["evidence_id"], hit["doc_number"], hit["legal_title"] or hit["title"], hit["section"],
                   hit["text"], hit["legal_status"], day("effective_from"), day("in_force_until"),
                   tuple(hit["repealed_by"] or ()),
                   tuple(re.sub(r"(\d{4})-(\d\d)-(\d\d)", r"\3/\2/\1", t) for t in hit["amended_by"] or ()))
