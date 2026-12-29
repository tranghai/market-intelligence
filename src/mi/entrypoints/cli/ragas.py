"""RAGAS scores for answers about legal texts that agent-check kept. Needs RAGAS (the eval extra of pyproject.toml).

  python -m mi ragas logs/agent_check_20261230_0900.jsonl
  python -m mi ragas logs/agent_check_20261230_0900.jsonl --only FTA-012

faithfulness: the share of what the answer says that the passages support. context recall: the share of the approved
answer that the passages support. Both are given by the judge model of .env, so they are estimates; keep the model the
same between runs."""
from __future__ import annotations

import argparse
from pathlib import Path
from statistics import mean

from mi.entrypoints import bootstrap
from mi.entrypoints.cli.agent_check import read_answers
from mi.entrypoints.settings import Settings

DEFAULT = ("FTA-005", "FTA-009", "FTA-010", "FTA-012", "FTA-014")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("answers", type=Path, help="the file agent-check wrote")
    parser.add_argument("--only", action="append", help=f"question id (repeatable; default: {', '.join(DEFAULT)})")


def run(args: argparse.Namespace, settings: Settings) -> int:
    chosen = [a for a in read_answers(args.answers) if a.id in (args.only or DEFAULT) and a.lines and a.contexts]
    if not chosen:
        print("Không có câu trả lời nào có đoạn văn bản để chấm trong file này.")
        return 1
    try:
        judge, scores = bootstrap.ragas_judge(settings), []
    except ModuleNotFoundError:
        print("DỪNG: thiếu RAGAS. Chạy: python -m pip install --only-binary=:all: ragas==0.4.4")
        return 1
    print("Câu       faithfulness  context recall")
    for a in chosen:
        try:
            scores.append(score := judge.score(a))
        except Exception as exc:  # noqa: BLE001 - RAGAS raises many kinds; one question must not stop the others
            print(f"{a.id:8}  LỖI {type(exc).__name__}: {str(exc)[:200]}")
            continue
        print(f"{a.id:8}  {score.faithfulness:12.2f}  {score.context_recall:14.2f}", flush=True)
    if scores:
        faithful, recall = mean(s.faithfulness for s in scores), mean(s.context_recall for s in scores)
        print(f"{'Trung bình':10}{faithful:12.2f}  {recall:14.2f}")
    return 0 if len(scores) == len(chosen) else 1
