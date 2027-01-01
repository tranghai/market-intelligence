"""Write a market brief on a topic in Vietnamese: a model plans 3 to 6 questions, the agents answer them at the same
time from the loaded data, and code checks every number of the answers and of the summary.

  python -m mi brief "Xuất khẩu cà phê của Việt Nam 11 tháng năm 2026"
  python -m mi brief --resume 20270101-093000

The brief is a Markdown file in data/briefs. Each finished step is kept, so that --resume goes on with a brief that
stopped, or asks again only the questions that got no answer. Exit code 1 when no question was answered."""
from __future__ import annotations

import argparse
import time
from datetime import date, datetime

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import BRIEFS_DIR, Settings
from mi.harness.application.brief import Brief, TopicRefused, as_markdown
from mi.harness.application.ports import ModelUnavailable
from mi.shared.infrastructure.llm.roles import LLMConfigError

AT_ONCE = 3                           # a free key refuses more requests than about 40 a minute


def add_arguments(parser: argparse.ArgumentParser) -> None:
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("topic", nargs="?")
    what.add_argument("--resume", metavar="ID", help="go on with this brief")
    parser.add_argument("--at-once", type=int, default=AT_ONCE, metavar="N",
                        help="questions answered together (%(default)s)")
    parser.add_argument("--no-web", action="store_true", help="never search the web, even without an answer")


def run(args: argparse.Namespace, settings: Settings) -> int:
    from mi.harness.infrastructure.orchestration.brief_graph import UnknownBrief
    brief_id = args.resume or f"{datetime.now():%Y%m%d-%H%M%S}"
    print(f"Bản tin số {brief_id}. Nếu dừng giữa chừng: python -m mi brief --resume {brief_id}")
    began = time.monotonic()
    try:
        with bootstrap.brief_graph(settings, brief_id, not args.no_web, _tell(began), at_once=args.at_once) as graph:
            brief = graph.resume() if args.resume else graph.write(args.topic, date.today())
    except TopicRefused as exc:
        print(f"Không lập được bản tin: {exc}.")
        return 1
    except UnknownBrief:
        print(f"Không có bản tin số {brief_id} trong {BRIEFS_DIR}.")
        return 1
    except (ModelUnavailable, LLMConfigError) as exc:
        print(f"DỪNG: {exc}. Kiểm tra bằng: python scripts/llm_check.py")
        return 1
    return _deliver(brief, settings)


def _tell(began: float):
    def tell(said: str) -> None:
        print(f"  {time.monotonic() - began:4.0f} giây  {said}", flush=True)
    return tell


def _deliver(brief: Brief, settings: Settings) -> int:
    text, path = as_markdown(brief), BRIEFS_DIR / f"{brief.id}.md"
    path.write_text(text, encoding="utf-8")
    print(f"\n{text}")
    print(f"{brief.answered}/{len(brief.sections)} câu có câu trả lời từ dữ liệu đã nạp | {brief.tokens_in_all} token | "
          f"{path}")
    if store := bootstrap.run_store(settings):
        store.save_brief(brief)
    return 0 if brief.answered else 1
