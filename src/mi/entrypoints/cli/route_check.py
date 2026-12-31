"""Check the first reading of a question: which agents it needs, and which industries it is about.

  python -m mi route-check                         # the 26 questions of evals/golden/routes_w2.yaml, a few minutes

Only that one step runs, so it is the quick check after a change of its prompt or of the labels in
config/agents/figures.yaml. Exit code 0 when every question is read as expected."""
from __future__ import annotations

import argparse
from datetime import date

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import GOLDEN_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.evaluation.application.check_routes import Route, check_routes


def add_arguments(parser: argparse.ArgumentParser) -> None:
    pass


def run(args: argparse.Namespace, settings: Settings) -> int:
    questions = {q["question"]: {agent: frozenset(labels) for agent, labels in q["expect"].items()}
                 for q in read_yaml(GOLDEN_DIR / "routes_w2.yaml")["questions"]}
    reader = bootstrap.question_reader(settings, one_model=True)
    checked = []
    for c in check_routes(questions, lambda question: reader.route(question, date.today())):
        checked.append(c)
        print(f"{'ĐẠT' if c.is_right else 'LỖI' if c.got is None else 'SAI':4} {c.question}", flush=True)
        if not c.is_right:
            print(f"     cần: {_shown(c.expected)} | được: {c.error if c.got is None else _shown(c.got)}", flush=True)
    right = sum(c.is_right for c in checked)
    print(f"\nĐọc đúng {right}/{len(checked)} câu")
    return 0 if right == len(checked) else 1


def _shown(route: Route) -> str:
    return "; ".join(f"{agent} {', '.join(sorted(labels))}".strip() for agent, labels in route.items()) \
        or "ngoài phạm vi"
