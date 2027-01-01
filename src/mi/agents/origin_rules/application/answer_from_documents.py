"""From a question about rules of origin to statements that can be found in the texts they name.

Code makes the first search and says what the register knows; a model decides whether to search again, and writes."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from mi.agents.evidence.application.checked_draft import checked_draft, evidence_of, numbered
from mi.agents.evidence.domain.passages import (
    Passage,
    agreements_without_text,
    describe_status,
    documents_named,
    lookups_beside,
    names_in,
    replaced_annexes,
    title_with_annex,
    with_full_numbers,
)
from mi.agents.origin_rules.application.ports import DocumentSpecialist
from mi.harness.application.agent import Agent, Task
from mi.harness.application.ports import GatewayTools
from mi.harness.application.reply import Reply
from mi.shared.domain.legal import agreements_in

MAX_SOURCES = 5
BESIDE = 2                            # passages for each lookup besides the question


class Reading:
    """The passages found for one question, numbered from 1 in the order they were found."""

    def __init__(self, gateway: GatewayTools, question: str, markets: list[str]):
        self._gateway, self._markets = gateway, markets
        # A text the question names is found even when it is no longer in force, to say so.
        self._with_expired = bool(documents_named(question))
        self.passages: list[Passage] = []

    def search(self, query: str, agreement: str | None = None, as_of: date | None = None) -> str:
        """The passages for the query, as text for a model."""
        found = self._find(query, max(5, 2 * len(agreements_in(query))), agreement=agreement,
                           as_of=as_of and as_of.isoformat())
        shown = {p.evidence_id for p in found}
        return numbered(self.passages, [p for p in self.passages if p.evidence_id in shown])

    def look_beside(self, question: str) -> None:
        for lookup in lookups_beside(question, self.passages):
            self._find(lookup.query, BESIDE, agreement=lookup.agreement, document=lookup.document)

    def _find(self, query: str, k: int, **within: str | None) -> list[Passage]:
        hits = self._gateway.call("search_documents", query=with_full_numbers(query), k=k,
                                  include_expired=self._with_expired, markets=self._markets, **within)
        found = [_passage(h) for h in hits if h["text"]]
        known = {p.evidence_id for p in self.passages}
        self.passages += [p for p in found if p.evidence_id not in known]
        return found


def question_about_texts(question: str, proposed: str) -> str:
    """The part of the question that a model picked out for the search, if it names what the question names."""
    return proposed if proposed.strip() and names_in(proposed) == names_in(question) else question


def origin_rules_agent(gateway: GatewayTools, specialist: DocumentSpecialist) -> Agent:
    def documents(task: Task, _: None) -> Reply:
        return answer_from_documents(gateway, specialist, task)
    return Agent((documents,), question_about_texts)


def answer_from_documents(gateway: GatewayTools, specialist: DocumentSpecialist, task: Task) -> Reply:
    """The whole question gives the markets, its part about texts everything else."""
    markets = [p["code"] for p in gateway.call("find_codes", text=task.question)["partners"]]
    question = task.part
    reading = Reading(gateway, question, markets)
    reading.search(question)
    if missing := agreements_without_text(question, reading.passages):
        return Reply([], [f"Hệ thống chưa có văn bản về {', '.join(missing)}."], [], not_loaded=True)
    reading.look_beside(question)
    specialist.search_more(question, task.today, numbered(reading.passages), reading.search)
    checked = checked_draft(specialist.write, question, reading.passages, given=question)
    # The model says that the passages do not answer the question.
    if not checked.sentences and not checked.rejected:
        read = len(reading.passages)
        specialist.search_more(question, task.today, numbered(reading.passages), reading.search, not_enough=True)
        if len(reading.passages) > read:
            checked = checked_draft(specialist.write, question, reading.passages, given=question)
    draft, rejected = checked.sentences, checked.rejected
    used = [reading.passages[n] for n in dict.fromkeys(n - 1 for s in draft for n in s.claims)]
    asked_about = [p for p in reading.passages if p.doc_number in documents_named(question)]
    notes = [line for p in [*asked_about, *(used or reading.passages)] if (line := describe_status(p))]
    notes += [why[0].upper() + why[1:] for s in draft for why in replaced_annexes(s.text, reading.passages)]
    if not draft:
        notes.insert(0, "Các đoạn văn bản tìm được không đủ để trả lời câu hỏi này. Văn bản liên quan:")
    elif checked.missing:
        notes.insert(0, checked.missing)
    sources = [gateway.call("get_evidence", evidence_id=p.evidence_id)["citation"] for p in used[:MAX_SOURCES]]
    return Reply([s.text for s in draft], list(dict.fromkeys(notes)), list(dict.fromkeys(sources)), rejected,
                 not_loaded=not draft and not rejected, evidence=evidence_of(draft, reading.passages),
                 partial=checked.missing is not None)


def _passage(hit: dict[str, Any]) -> Passage:
    def day(name: str) -> date | None:
        return date.fromisoformat(str(hit[name])[:10]) if hit[name] else None
    title = title_with_annex(hit["legal_title"] or hit["title"], hit["title"])
    return Passage(hit["evidence_id"], hit["doc_number"], title, hit["section"],
                   hit["text"], hit["legal_status"], day("effective_from"), day("in_force_until"),
                   tuple(hit["repealed_by"] or ()),
                   tuple(re.sub(r"(\d{4})-(\d\d)-(\d\d)", r"\3/\2/\1", t) for t in hit["amended_by"] or ()))
