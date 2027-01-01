"""Search every golden question about legal texts in three ways: by meaning, by words, and by both, as the agent does.

  python -m mi compare-search
  python -m mi compare-search --k 3
  python -m mi compare-search --rerank        # a fourth way: both, then read again by a reranker (2.3 GB, once)

No chat model is asked. "Đủ văn bản": every text the answer rests on is among the hits. "Đúng điều": for the questions
whose golden answer names an article, a passage of it is among the hits. The rest of the search is the same for all
of them: the agreement a question names, the texts in force on its day, and passages of related texts."""
from __future__ import annotations

import argparse
from dataclasses import replace
from statistics import median

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import GOLDEN_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.retrieval.application.compare_searches import Found, search_all
from mi.retrieval.application.golden_check import RetrievalCheck
from mi.shared.infrastructure.qdrant.vector_index import BOTH

WAYS = {"theo nghĩa": ("dense",), "theo từ": ("sparse",), "kết hợp": BOTH}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--k", type=int, default=8, help="hits per search")
    parser.add_argument("--rerank", action="store_true", help="also with a reranker")


def run(args: argparse.Namespace, settings: Settings) -> int:
    questions = [q for q in read_yaml(GOLDEN_DIR / "fta_w1.yaml")["questions"] if q["expected_doc_numbers"]]
    embedder = bootstrap.embedder(settings)
    results: dict[str, list[Found]] = {}
    embedder.embed(["làm nóng"])                             # so that the first way is not timed with the loading
    ways = {name: (vectors, None) for name, vectors in WAYS.items()}
    if args.rerank:
        ways["kết hợp, xếp lại"] = (BOTH, bootstrap.reranker(replace(settings, reranker="bge")))
    with bootstrap.gateway_connection(settings) as conn:
        for way, (vectors, reranker) in ways.items():
            parts = (bootstrap.vector_index(settings, vectors), embedder, reranker)
            tools = bootstrap.retrieval_tools(conn, lambda parts=parts: parts)
            results[way] = search_all(questions, RetrievalCheck.of(tools, args.k))
    _show(results)
    return 0


def _show(results: dict[str, list[Found]]) -> None:
    print(f"{'Câu':9}" + "".join(f"{way:>26}" for way in results))
    for row in zip(*results.values(), strict=True):
        print(f"{row[0].question:9}" + "".join(f"{_cell(found):>26}" for found in row))
    print()
    for way, found in results.items():
        with_article = [f for f in found if f.articles]
        places = [f.place for f in with_article if f.place]
        print(f"{way:16} đủ văn bản {sum(f.texts for f in found)}/{len(found)}, "
              f"đúng điều {len(places)}/{len(with_article)}, đứng đầu {places.count(1)}, "
              f"một câu {median(f.seconds for f in found):.2f} giây")


def _cell(found: Found) -> str:
    text = "đủ" if found.texts else "THIẾU"
    if not found.articles:
        return text
    return f"{text}, điều ở hạng {found.place}" if found.place else f"{text}, không thấy điều"
