"""From a question about rules of origin to statements that can be found in the texts they name.

Code makes the first search and says what the register knows; a model decides whether to search again, and writes."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from mi.research.application.ports import DocumentSpecialist, GatewayTools
from mi.research.application.reply import Reply
from mi.research.domain.claims import Sentence
from mi.research.domain.passages import (
    Passage,
    agreements_not_in,
    agreements_without_text,
    denials_not_in,
    describe_status,
    documents_named,
    names_in,
    not_written,
    with_full_numbers,
)
from mi.shared.domain.legal import agreements_in

MAX_DRAFTS = 2
MAX_SOURCES = 5


class Reading:
    """The passages found for one question, numbered from 1 in the order they were found."""

    def __init__(self, gateway: GatewayTools, question: str, markets: list[str]):
        self._gateway, self._markets = gateway, markets
        # A text the question names is found even when it is no longer in force, to say so.
        self._with_expired = bool(documents_named(question))
        self.passages: list[Passage] = []

    def search(self, query: str, agreement: str | None = None, as_of: date | None = None) -> str:
        """The passages for the query, as text for a model."""
        hits = self._gateway.call("search_documents", query=with_full_numbers(query), agreement=agreement,
                                  k=max(5, 2 * len(agreements_in(query))), as_of=as_of and as_of.isoformat(),
                                  include_expired=self._with_expired, markets=self._markets)
        found = [_passage(h) for h in hits if h["text"]]
        known = {p.evidence_id for p in self.passages}
        self.passages += [p for p in found if p.evidence_id not in known]
        return self.as_text([p for p in self.passages if p.evidence_id in {f.evidence_id for f in found}])

    def as_text(self, passages: list[Passage]) -> str:
        return "\n\n".join(f"[{self.passages.index(p) + 1}] {p.title} | {p.section} | "
                           f"{describe_status(p) or 'không rõ hiệu lực'}\n{p.text}" for p in passages)


def question_about_texts(question: str, proposed: str) -> str:
    """The part of the question that a model picked out for the search, if it names what the question names."""
    return proposed if proposed.strip() and names_in(proposed) == names_in(question) else question


def answer_from_documents(gateway: GatewayTools, specialist: DocumentSpecialist, question: str, today: date,
                          part: str = "") -> Reply:
    """part: what a model picked out of the question as its part about texts. The whole question gives the markets."""
    markets = [p["code"] for p in gateway.call("find_codes", text=question)["partners"]]
    question = question_about_texts(question, part)
    reading = Reading(gateway, question, markets)
    first = reading.search(question)
    if missing := agreements_without_text(question, reading.passages):
        return Reply([], [f"Hệ thống chưa có văn bản về {', '.join(missing)}."], [])
    specialist.search_more(question, today, first, reading.search)
    draft, rejected = _checked_draft(specialist, question, reading)
    if not draft and not rejected:                     # the model says the passages do not answer the question
        read = len(reading.passages)
        specialist.search_more(question, today, reading.as_text(reading.passages), reading.search, not_enough=True)
        if len(reading.passages) > read:
            draft, rejected = _checked_draft(specialist, question, reading)
    used = [reading.passages[n] for n in dict.fromkeys(n - 1 for s in draft for n in s.claims)]
    asked_about = [p for p in reading.passages if p.doc_number in documents_named(question)]
    notes = [line for p in [*asked_about, *(used or reading.passages)] if (line := describe_status(p))]
    if not draft:
        notes.insert(0, "Các đoạn văn bản tìm được không đủ để trả lời câu hỏi này. Văn bản liên quan:")
    sources = [gateway.call("get_evidence", evidence_id=p.evidence_id)["citation"] for p in used[:MAX_SOURCES]]
    return Reply([s.text for s in draft], list(dict.fromkeys(notes)), list(dict.fromkeys(sources)), rejected)


def _checked_draft(specialist: DocumentSpecialist, question: str, reading: Reading) -> tuple[list[Sentence], list[str]]:
    """The sentences that may be shown, and why others may not. In the last draft only the wrong ones are left out."""
    rejected: list[str] = []
    good: list[Sentence] = []
    for _ in range(MAX_DRAFTS):
        draft = specialist.write(question, reading.as_text(reading.passages), rejected)
        wrong = [(s, why) for s in draft if (why := _problem(s, question, reading.passages))]
        good = [s for s in draft if s not in [w for w, _ in wrong]]
        if not wrong:
            break
        rejected += [f"Câu “{s.text}” {why}" for s, why in wrong]
    return good, rejected


def _problem(sentence: Sentence, question: str, passages: list[Passage]) -> str | None:
    if not sentence.claims or not all(1 <= n <= len(passages) for n in sentence.claims):
        return "không trỏ tới đúng số thứ tự của đoạn văn bản."
    cited = [passages[n - 1] for n in sentence.claims]
    absent = [*not_written(sentence.text, cited, question), *agreements_not_in(sentence.text, cited),
              *denials_not_in(sentence.text, cited)]
    return f"có chi tiết không nằm trong đoạn nó trỏ tới: {', '.join(absent)}." if absent else None


def _passage(hit: dict[str, Any]) -> Passage:
    def day(name: str) -> date | None:
        return date.fromisoformat(str(hit[name])[:10]) if hit[name] else None
    return Passage(hit["evidence_id"], hit["doc_number"], hit["legal_title"] or hit["title"], hit["section"],
                   hit["text"], hit["legal_status"], day("effective_from"), day("in_force_until"),
                   tuple(hit["repealed_by"] or ()),
                   tuple(re.sub(r"(\d{4})-(\d\d)-(\d\d)", r"\3/\2/\1", t) for t in hit["amended_by"] or ()))
