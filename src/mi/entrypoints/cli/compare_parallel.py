"""Measure whether the questions of a brief are answered sooner side by side than one by one.

  python -m mi compare-parallel                    # 2 topics of 4 questions, 3 times each way, about 20 minutes
  python -m mi compare-parallel --rounds 1 --at-once 2

The questions are fixed in evals/golden/briefs_w2.yaml. Each way runs every agent, model and check that a brief runs.
Every timing is kept in logs/. Exit code 0 when side by side is faster on every topic and answers as many questions."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, replace
from datetime import date, datetime
from itertools import count

from mi.entrypoints import bootstrap
from mi.entrypoints.cli.brief import AT_ONCE
from mi.entrypoints.settings import GOLDEN_DIR, LOGS_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.evaluation.application.compare_research import Timing, compare, verdicts
from mi.harness.application.brief import Brief, Outline, SubQuestion


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--rounds", type=int, default=3, metavar="N", help="times each way (%(default)s)")
    parser.add_argument("--at-once", type=int, default=AT_ONCE, metavar="N",
                        help="questions answered together (%(default)s)")


def run(args: argparse.Namespace, settings: Settings) -> int:
    topics = {t["topic"]: Outline(t["topic"], tuple(SubQuestion(**p) for p in t["parts"]))
              for t in read_yaml(GOLDEN_DIR / "briefs_w2.yaml")["topics"]}
    search = bootstrap.search_parts(settings)
    search()                                                 # loading the embedding model is no part of either way
    untraced = replace(settings, langsmith_key=None)         # nor is sending the trace
    stamp, number = f"{datetime.now():%Y%m%d-%H%M%S}", count(1)

    def write(topic: str, outline: Outline, at_once: int) -> Brief:
        with bootstrap.brief_graph(untraced, f"{stamp}-{next(number)}", False, lambda _: None, at_once=at_once,
                                   search=search) as graph:
            return graph.write(topic, date.today(), outline)
    timings = []
    LOGS_DIR.mkdir(exist_ok=True)
    keep = LOGS_DIR / f"parallel_{stamp}.jsonl"
    with keep.open("w", encoding="utf-8") as file:
        for t in compare(topics, args.rounds, args.at_once, write):
            timings.append(t)
            file.write(json.dumps(asdict(t), ensure_ascii=False) + "\n")
            file.flush()
            print(_line(t), flush=True)
    return _conclude(timings, args.at_once)


def _line(t: Timing) -> str:
    way = "tuần tự  " if t.at_once == 1 else "song song"
    return (f"{way} {t.seconds:6.1f} giây  {t.answered} câu có trả lời  {t.tokens:>7} token  "
            f"{t.refused} lần 429  {t.stood_in} lần đổi model  {t.topic}")


def _conclude(timings: list[Timing], at_once: int) -> int:
    found = verdicts(timings)
    print(f"\nGiữa các lượt, song song tối đa {at_once} câu:")
    for v in found:
        print(f"  {v.topic}: tuần tự {v.one_by_one:.1f} giây, song song {v.side_by_side:.1f} giây, "
              f"{'nhanh' if v.is_faster else 'CHẬM'} {v.one_by_one / v.side_by_side:.2f} lần"
              + ("" if v.same_answers else "; SỐ CÂU TRẢ LỜI ĐƯỢC KHÁC NHAU giữa các lượt"))
    done = all(v.is_faster and v.same_answers for v in found)
    print("ĐẠT: song song nhanh hơn với cùng số câu trả lời." if done else "CHƯA ĐẠT: xem các dòng trên.")
    return 0 if done else 1
