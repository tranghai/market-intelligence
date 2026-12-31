"""Put the golden questions to the agent, grade every answer and keep it. The web is left out.

  python -m mi agent-check                                  # all 50 questions, about an hour on the free endpoint
  python -m mi agent-check --only EXP-03 --only MIX        # one question, and a whole group
  python -m mi agent-check --judge                          # a second model also reads each answer
  python -m mi agent-check --keep logs/answers.jsonl --resume      # go on after a stop

ĐẠT: every expected number and name is there. CHƯA CÓ: the agent says the data is missing although an answer was
expected. SAI: something is wrong or not said. LỖI: the model did not answer; --resume asks those again. After
each the run waits PAUSE_S, because a free endpoint limits the calls in a minute; after MAX_SILENT in a row it stops.
Exit code 0 when no answer is wrong and the run was not stopped."""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from dataclasses import asdict
from datetime import date, datetime
from functools import partial
from pathlib import Path
from statistics import median

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import GOLDEN_DIR, LOGS_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.evaluation.application.check_agent import CheckedAnswer, GoldenQuestion, check_agent, golden_question

FILES = ("export_w1.yaml", "import_w1.yaml", "fta_w1.yaml", "sectors_w2.yaml")
GROUPS = ("EXP", "IMP", "FTA", "MAR", "ECO", "FNB", "MIX")
MAX_SILENT = 3
PAUSE_S = 60
MARKS = {"pass": "ĐẠT", "refused": "CHƯA CÓ", "wrong": "SAI", "failed": "LỖI"}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--only", action="append", help="question id or group, e.g. EXP-03 or MAR (repeatable)")
    parser.add_argument("--judge", action="store_true", help="also ask the judge model of .env")
    parser.add_argument("--keep", type=Path, help="file for the answers (default: logs/agent_check_<time>.jsonl)")
    parser.add_argument("--resume", action="store_true", help="skip the questions that --keep already has an answer to")


def run(args: argparse.Namespace, settings: Settings) -> int:
    keep = args.keep or LOGS_DIR / f"agent_check_{datetime.now():%Y%m%d_%H%M}.jsonl"
    kept = [a for a in read_answers(keep) if a.outcome != "failed"] if args.resume and keep.exists() else []
    only, done = set(args.only or ()), {a.id for a in kept}
    questions = [q for q in golden_questions(date.today())
                 if (not only or {q.id, q.id.partition("-")[0]} & only) and q.id not in done]
    search = bootstrap.search_parts(settings)
    agent = partial(bootstrap.question_graph, settings, web=False, search=search, one_model=True)
    answers = check_agent(questions, agent,
                          bootstrap.answer_judge(settings) if args.judge else None)
    keep.parent.mkdir(parents=True, exist_ok=True)
    silent = 0
    with keep.open("a", encoding="utf-8") as file:
        for a in answers:
            file.write(json.dumps(asdict(a), ensure_ascii=False) + "\n")
            file.flush()
            kept.append(a)
            print(_line(a), flush=True)
            silent = silent + 1 if a.outcome == "failed" else 0
            if silent == MAX_SILENT:
                print(f"DỪNG: model không trả lời {MAX_SILENT} câu liền. Xem: python scripts/llm_check.py")
                break
            if silent:
                time.sleep(PAUSE_S)
    _summary(kept)
    print(f"Câu trả lời ở: {keep}")
    return 1 if silent == MAX_SILENT or any(a.outcome == "wrong" for a in kept) else 0


def golden_questions(today: date) -> list[GoldenQuestion]:
    signs = read_yaml(GOLDEN_DIR / "agent_expect.yaml")
    return [golden_question(raw, signs[raw["id"]], today) for name in FILES
            for raw in read_yaml(GOLDEN_DIR / name)["questions"]]


def read_answers(path: Path) -> list[CheckedAnswer]:
    """The last answer to each question."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return list({r["id"]: CheckedAnswer(**r) for r in rows}.values())


def _line(a: CheckedAnswer) -> str:
    line = f"{MARKS[a.outcome]:8} {a.id:8} {a.seconds:6.1f} giây  {a.question}"
    if a.outcome != "pass":
        line += f"\n         thiếu: {', '.join(a.missing) or 'không'} | có ý sai: {', '.join(a.unwanted) or 'không'}"
        line += "\n         " + a.shown.replace("\n", "\n         ")
    if a.judged_correct is not None and a.judged_correct != (a.outcome == "pass"):
        line += f"\n         Model chấm khác: {'đúng' if a.judged_correct else 'sai'}. {a.judge_reason}"
    return line


def _summary(answers: list[CheckedAnswer]) -> None:
    if not answers:
        return
    counts = Counter(a.outcome for a in answers)
    seconds = sorted(a.seconds for a in answers)
    print("\n" + ", ".join(f"{MARKS[o]} {counts[o]}" for o in MARKS if counts[o]) + f" trên {len(answers)} câu")
    for group in GROUPS:
        if mine := [a for a in answers if a.id.startswith(group)]:
            print(f"  {group}: {sum(a.outcome == 'pass' for a in mine)}/{len(mine)}")
    if judged := [a for a in answers if a.judged_correct is not None]:
        print(f"  Model chấm: đúng {sum(a.judged_correct for a in judged)}/{len(judged)}")
    print(f"  Thời gian: giữa {median(seconds):.1f} giây, 95% dưới {seconds[int(len(seconds) * 0.95) - 1]:.1f} giây, "
          f"lâu nhất {seconds[-1]:.1f} giây")
