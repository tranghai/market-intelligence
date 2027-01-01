"""Passages from documents for a question.

The index only proposes chunks; text, rights and evidence come from the database, so a withdrawn document or a
dataset no longer approved drops out even if the index still holds its points.

Legal texts are checked against the register for the day as_of: a text already repealed or not yet in force
drops out unless include_expired.

Markets: a text whose title in the register names other countries only ("... dệt may sang Mê-hi-cô") says nothing
about the markets asked for, and drops out.

Agreements: when one is given, or the question names some, only their texts are searched, each agreement on its
own, and the hits take turns, so a comparison sees all of them. When none of them has a loaded text there are no hits.
Document: when a number is given, only that text is searched, and nothing is added.

Reranking: the index compares vectors made before anyone asked. A reranker, when there is one, reads the question with
each of the best RERANKED usable chunks and puts them in a new order; the k best of that order are the hits.

HS codes: a table of product rules says "Chương 9" where a question says "HS 0901", and its rows are too short for
either index to find. So when the question names codes, the rows for them come after the k hits, from the same texts.

After those come up to MAX_RELATED more: one passage from each text that amends, corrects or is amended by a text
found, or that the question names. "related" says why it is there."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from itertools import islice, zip_longest
from typing import Any

from mi.retrieval.application.codes import find_codes
from mi.retrieval.application.ports import NameReader, PassageReader, Reranker
from mi.shared.application.ports.embedding import Embedder, Vectors
from mi.shared.application.ports.vector_index import VectorIndex
from mi.shared.domain.legal import NOT_IN_FORCE, agreements_in, doc_numbers_in, hs_codes_in, relation_seen_from

MAX_HITS = 20
MAX_TEXT = 2000
MAX_RELATED = 2
MAX_PROPOSED = 60
RERANKED = 20
MAX_CODES = 3
RULES = 2                             # passages for each HS code: a rule is often there twice, as text and as a table

Hit = dict[str, Any]


@dataclass
class _Search:
    reader: PassageReader
    index: VectorIndex
    vectors: Vectors
    dataset: str | None
    tenant: str | None
    day: str
    include_expired: bool
    markets: list[str]
    names: NameReader
    query: str
    reranker: Reranker | None

    def best(self, limit: int, document_ids: list[str] | None = None) -> list[Hit]:
        """The best usable hits."""
        if self.reranker is None:
            return self._proposed(limit, document_ids)
        hits = self._proposed(max(limit, RERANKED), document_ids)
        scores = self.reranker.scores(self.query, [f"{h['title']}, {h['section']}\n{h['text'] or ''}" for h in hits])
        ranked = sorted(zip(hits, scores, strict=True), key=lambda pair: -pair[1])
        return [hit | {"score": round(score, 4)} for hit, score in ranked[:limit]]

    def _proposed(self, limit: int, document_ids: list[str] | None) -> list[Hit]:
        """In the order of the index. Asks for more than needed, because some drop out here."""
        proposed = MAX_PROPOSED if self.markets else min(limit * 3, MAX_PROPOSED)
        found = self.index.search(self.vectors, proposed, dataset=self.dataset, tenant=self.tenant,
                                  document_ids=document_ids)
        return list(islice(self._usable([(f.chunk_id, f.score) for f in found]), limit))

    def rules_for(self, hs_code: str, document_ids: list[str]) -> list[Hit]:
        """The rows of the tables of rules in these texts that hold for the code."""
        proposed = [(chunk_id, 0.0) for chunk_id in self.reader.rule_chunks(document_ids, hs_code)]
        return [hit | {"related": f"rule for HS {hs_code}"} for hit in islice(self._usable(proposed), RULES)]

    def _usable(self, proposed: Iterable[tuple[str, float]]) -> Iterator[Hit]:
        """Those that may be shown for this question, with their text. proposed: chunk ids, each with its score."""
        scores = dict(proposed)
        rows = self.reader.chunks(list(scores), self.day)
        for chunk_id, score in scores.items():
            row = rows.get(chunk_id)
            if row is None or (row["legal_status"] in NOT_IN_FORCE and not self.include_expired):
                continue
            if not self._is_about_elsewhere(row["legal_title"]):
                yield _hit(row, score, self.day)

    def _is_about_elsewhere(self, legal_title: str | None) -> bool:
        if not self.markets or not legal_title:
            return False
        named = {p["code"] for p in find_codes(self.names, legal_title)["partners"]}
        return bool(named) and named.isdisjoint(self.markets)


def search_documents(reader: PassageReader, names: NameReader, index: VectorIndex, embedder: Embedder, query: str,
                     k: int = 5, *,
                     dataset: str | None = None, tenant: str | None = None, as_of: str | None = None,
                     include_expired: bool = False, agreement: str | None = None,
                     markets: list[str] | None = None, document: str | None = None,
                     reranker: Reranker | None = None) -> list[Hit]:
    k = max(1, min(int(k), MAX_HITS))
    day = (date.fromisoformat(as_of) if as_of else date.today()).isoformat()
    search = _Search(reader, index, embedder.embed([query])[0], dataset, tenant, day, include_expired,
                     markets or [], names, query, reranker)

    if document:
        ids = reader.documents_numbered(document)
        return search.best(k, ids) if ids else []
    agreements = [agreement.strip().upper()] if agreement else agreements_in(query)
    texts = [ids for a in agreements if (ids := reader.documents_of_agreement(a))]
    per_agreement = [search.best(k, ids) for ids in texts]
    if agreements:                    # none of the others when a named one has no text
        hits = [h for turn in zip_longest(*per_agreement) for h in turn if h][:k]
    else:
        hits = search.best(k)
        texts = [reader.documents_numbered(n) for n in dict.fromkeys(h["doc_number"] for h in hits) if n]
    for code in hs_codes_in(query)[:MAX_CODES]:
        known = {h["chunk_id"] for h in hits}
        hits += [h for ids in texts for h in search.rules_for(code, ids) if h["chunk_id"] not in known]
    for number, why in _related(reader, query, hits, day):
        hits += [{**h, "related": why} for h in search.best(1, reader.documents_numbered(number))]
    return hits


def _related(reader: PassageReader, query: str, hits: list[Hit], day: str) -> list[tuple[str, str]]:
    """(doc_number, why) of loaded texts the answer also depends on."""
    found = list(dict.fromkeys(h["doc_number"] for h in hits if h["doc_number"]))
    wanted = dict.fromkeys(doc_numbers_in(query), "named in the question")
    for number in found:
        for relation in reader.amendments(number, day):
            other, why = relation_seen_from(number, *relation)
            wanted.setdefault(other, why)
    loaded = reader.loaded_numbers(list(wanted))
    return [(n, why) for n, why in wanted.items() if n not in found and n in loaded][:MAX_RELATED]


def _hit(row: dict[str, Any], score: float, day: str) -> Hit:
    text = row["text"] or ""
    if row["retention"] == "excerpt_only":
        text = text[: row["excerpt_max_chars"] or 300]
    return {"chunk_id": row["chunk_id"], "evidence_id": row["evidence_id"], "score": round(score, 4),
            "title": row["title"], "legal_title": row["legal_title"], "dataset_code": row["dataset_code"],
            "doc_type": row["doc_type"],
            "pages": [row["page_from"], row["page_to"]], "section": " > ".join(row["section_path"] or []),
            "url": row["canonical_url"], "published_at": row["published_at"], "may_quote": row["may_quote"],
            "doc_number": row["doc_number"], "legal_status": row["legal_status"] if row["doc_number"] else None,
            "status_on": day, "effective_from": row["effective_from"], "in_force_until": row["in_force_until"],
            "repealed_by": row["repealed_by"], "amended_by": row["amended_by"], "related": None,
            "text": text[:MAX_TEXT] if row["retention"] != "metadata_only" else None}
