"""How well one way of searching finds what the golden questions about legal texts need, on two scales: every text the
answer rests on, and the place of the first passage from an article the answer rests on."""
from __future__ import annotations

import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from mi.retrieval.application.golden_check import RetrievalCheck, judge_retrieval

_ARTICLES = re.compile(r"Điều (\d+)(?:–(\d+))?")


@dataclass(frozen=True)
class Found:
    question: str
    texts: bool                       # every expected text is among the hits
    articles: set[int]                # what the golden set names; empty: no article to look for
    place: int | None                 # of the first hit from one of them, 1 is the top
    seconds: float


def expected_articles(location: str) -> set[int]:
    """{5, 7} for "Điều 5, Điều 7; Phụ lục I" and {19, 20, 21} for "Điều 19–21"."""
    return {n for first, last in _ARTICLES.findall(location) for n in range(int(first), int(last or first) + 1)}


def search_all(questions: list[dict[str, Any]], check: RetrievalCheck) -> list[Found]:
    """Questions whose texts are not loaded are left out."""
    found = []
    for q in questions:
        began = perf_counter()
        hits = check.search(q["question"], q["as_of"].isoformat())
        seconds = perf_counter() - began
        state = judge_retrieval(q, hits, check.status, check.loaded)["state"]
        if state != "NOT_LOADED":
            articles = expected_articles(q["expected_location"])
            found.append(Found(q["id"], state == "PASS", articles,
                               _place(hits, q["expected_doc_numbers"], articles), seconds))
    return found


def _place(hits: list[dict[str, Any]], numbers: list[str], articles: set[int]) -> int | None:
    for place, hit in enumerate(hits, 1):
        article = re.search(r"(?:^|> )Điều (\d+)\b", hit["section"])
        in_annex = hit["section"].lower().startswith("phụ lục")
        if article and not in_annex and int(article[1]) in articles and hit["doc_number"] in numbers:
            return place
    return None
