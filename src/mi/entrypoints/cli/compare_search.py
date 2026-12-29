"""Search every golden question about legal texts in three ways: by meaning, by words, and by both, as the agent does.

  python -m mi compare-search
  python -m mi compare-search --k 3

No chat model is asked. "Đủ văn bản": every text the answer rests on is among the hits. "Đúng điều": for the questions
whose golden answer names an article, a passage of it is among the hits. The rest of the search is the same for all
three: the agreement a question names, the texts in force on its day, and passages of related texts."""
from __future__ import annotations

import argparse

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import GOLDEN_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.retrieval.application.compare_searches import Found, search_all
from mi.retrieval.application.golden_check import RetrievalCheck

WAYS = {"theo nghĩa": ("dense",), "theo từ": ("sparse",), "kết hợp": ("dense", "sparse")}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--k", type=int, default=8, help="hits per search")


def run(args: argparse.Namespace, settings: Settings) -> int:
    questions = [q for q in read_yaml(GOLDEN_DIR / "fta_w1.yaml")["questions"] if q["expected_doc_numbers"]]
    embedder = bootstrap.embedder(settings)
    results: dict[str, list[Found]] = {}
    with bootstrap.gateway_connection(settings) as conn:
        for way, vectors in WAYS.items():
            index = bootstrap.vector_index(settings, vectors)
            tools = bootstrap.retrieval_tools(conn, lambda index=index: (index, embedder))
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
        print(f"{way:12} đủ văn bản {sum(f.texts for f in found)}/{len(found)}, "
              f"đúng điều {len(places)}/{len(with_article)}, đứng đầu {places.count(1)}")


def _cell(found: Found) -> str:
    text = "đủ" if found.texts else "THIẾU"
    if not found.articles:
        return text
    return f"{text}, điều ở hạng {found.place}" if found.place else f"{text}, không thấy điều"
