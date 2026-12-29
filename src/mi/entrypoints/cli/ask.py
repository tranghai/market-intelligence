"""Ask one question in Vietnamese. A model reads it and writes the answer; code fetches, calculates and checks.

  python -m mi ask "Xuất khẩu cà phê 11 tháng năm 2026 tăng hay giảm so với cùng kỳ, xét cả lượng và giá trị?"
  python -m mi ask "Quy tắc xuất xứ EVFTA hiện nay có thể chỉ dựa vào Thông tư 11/2020 không?"

Needs MI_GATEWAY_DSN and the key of the model provider (docs/RUN.md). With LANGSMITH_API_KEY every step is traced in
the LangSmith project LANGSMITH_PROJECT. Exit code 1 when there is no answer."""
from __future__ import annotations

import argparse
import time
from datetime import date

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings
from mi.research.application.ports import ModelUnavailable
from mi.research.application.reply import as_text
from mi.shared.infrastructure.llm.roles import LLMConfigError


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("question")
    parser.add_argument("--no-web", action="store_true", help="never search the web, even without an answer")
    parser.add_argument("--why", action="store_true", help="also print the sentences of the model that were refused")


def run(args: argparse.Namespace, settings: Settings) -> int:
    started = time.monotonic()
    try:
        with bootstrap.question_graph(settings, web=not args.no_web) as graph:
            reply = graph.answer(args.question, date.today())
            seconds = time.monotonic() - started
    except (ModelUnavailable, LLMConfigError) as exc:
        print(f"DỪNG: {exc}. Kiểm tra bằng: python scripts/llm_check.py")
        return 1
    if reply.lines:
        print(as_text(reply.lines))
    if reply.from_web:
        print("\nTừ web, chưa kiểm duyệt, không dùng để tính toán:\n" + " ".join(reply.from_web))
    refused = reply.rejected if args.why else []
    for title, lines in (("Lưu ý", reply.notes), ("Nguồn", reply.sources), ("Câu bị từ chối", refused)):
        if lines:
            print("\n".join([f"\n{title}:", *(f"- {line}" for line in lines)]))
    used = "; ".join(f"{model}: {n[0]} token vào, {n[1]} token ra" for model, n in graph.tokens().items())
    print(f"\n{seconds:.1f} giây | {used} | trace LangSmith: {'có' if settings.langsmith_key else 'tắt'}")
    return 0 if reply.lines or reply.from_web else 1
