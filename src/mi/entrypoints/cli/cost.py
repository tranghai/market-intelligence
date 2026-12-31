"""What a question costs with each model, and what a month of questions saves, from the answers agent-check kept.

  python -m mi cost logs/agent_check_20261230_0900.jsonl
  python -m mi cost logs/agent_check_20261230_0900.jsonl --minutes-by-hand 40

Tokens are measured. Prices and assumptions are in evals/costs.yaml, each marked price or assumed."""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
from statistics import mean
from typing import Any

from mi.entrypoints.cli.agent_check import read_answers
from mi.entrypoints.settings import COSTS_FILE, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.evaluation.application.check_agent import CheckedAnswer
from mi.evaluation.domain.cost import Price, Workload, business

GROUPS = {"Số liệu": ("EXP", "IMP"), "Văn bản FTA": ("FTA",)}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("answers", type=Path, help="the file agent-check wrote")
    parser.add_argument("--minutes-by-hand", type=Decimal, help="instead of the one in evals/costs.yaml")


def run(args: argparse.Namespace, settings: Settings) -> int:
    answers, given = [a for a in read_answers(args.answers) if a.tokens], read_yaml(COSTS_FILE)
    if not answers:
        print("File không có câu trả lời nào có số token.")
        return 1
    prices = [Price(p["model"], Decimal(str(p["input"])), Decimal(str(p["output"]))) for p in given["prices"]]
    print(f"Token mỗi câu (đo được, {len(answers)} câu)")
    for name, prefixes in {**GROUPS, "Trung bình": ("",)}.items():
        if mine := [_tokens(a) for a in answers if a.id.startswith(prefixes)]:
            print(f"  {name:12} vào {mean(t[0] for t in mine):8,.0f}  ra {mean(t[1] for t in mine):6,.0f}")
    passed = Decimal(sum(a.outcome == "pass" for a in answers)) / len(answers)
    work = _workload(given, args.minutes_by_hand, passed)
    print(f"\nTỷ lệ câu dùng được: {passed:.0%} (đo được). Giả định: {work.questions_per_month} câu một tháng, "
          f"làm tay {work.minutes_by_hand} phút, đọc lại {work.minutes_to_review} phút.")
    print(f"\n{'Model':16} {'USD mỗi câu':>12} {'USD một tháng':>14} {'Lợi ích tháng':>14} {'ROI năm đầu':>12} "
          f"{'Hòa vốn khi làm tay':>20}")
    for price in prices:
        each = Decimal(mean(price.of(_tokens(a)) for a in answers))
        result = business(work, each)
        print(f"{price.model:16} {each:12.5f} {result.running_usd:14,.2f} {result.benefit_usd:14,.2f} "
              f"{result.first_year_roi:12.0%} {result.break_even_minutes:15.1f} phút")
    print("\nMột tháng gồm model và máy chủ. Trừ token, tỷ lệ ĐẠT, giá model, mọi số là giả định (evals/costs.yaml).")
    return 0


def _tokens(a: CheckedAnswer) -> tuple[int, int]:
    return sum(t[0] for t in a.tokens.values()), sum(t[1] for t in a.tokens.values())


def _workload(given: dict[str, Any], minutes_by_hand: Decimal | None, passed: Decimal) -> Workload:
    def value(name: str) -> Decimal:
        return Decimal(str(given[name]["value"]))
    hourly = value("hourly_cost_vnd") / value("usd_vnd")
    return Workload(int(value("questions_per_month")), minutes_by_hand or value("minutes_by_hand"),
                    value("minutes_to_review"), passed, hourly, value("server_usd_per_month"),
                    value("build_hours") * hourly * 2)
