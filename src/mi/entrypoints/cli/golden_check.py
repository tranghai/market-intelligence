"""Check the golden sets against the database, through the same tools as an agent.

  python -m mi golden-check                         # export numbers + FTA files
  python -m mi golden-check --retrieval             # also search each FTA question (needs Qdrant)
  python -m mi golden-check --file other.yaml --only EXP-03

Connects like the gateway (MI_GATEWAY_DSN, as mi_app), so a number only counts when an agent could read it too: a
dataset that is not approved shows as missing. Exit code 0 when every check passes."""
from __future__ import annotations

import argparse
from typing import Any

from mi.application.evaluation.golden_check import OK_STATES, RetrievalCheck, check_ids, count_states
from mi.application.evaluation.golden_check import run as run_checks
from mi.application.retrieval.tools import RetrievalTools
from mi.entrypoints import bootstrap
from mi.entrypoints.settings import GOLDEN_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml

DEFAULT_FILES = [GOLDEN_DIR / "export_w1.yaml", GOLDEN_DIR / "fta_w1.yaml"]
NOTES = {"MISSING": "MISSING: no such row an agent can read. Either the file was not loaded, or the dataset "
                    "is not approved (catalog.can_fetch).",
         "NOT_LOADED": "NOT_LOADED: the legal text is in the register but no document with that number is loaded yet."}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--file", action="append", help="golden set file (repeatable; default: export and FTA)")
    parser.add_argument("--only", action="append", help="question id, e.g. EXP-03 (repeatable)")
    parser.add_argument("--retrieval", action="store_true", help="search FTA questions (needs Qdrant and the embedder)")
    parser.add_argument("--k", type=int, default=8, help="hits per retrieval search")


def run(args: argparse.Namespace, settings: Settings) -> int:
    results: list[dict[str, Any]] = []
    with bootstrap.gateway_connection(settings) as conn:
        tools = bootstrap.retrieval_tools(conn, bootstrap.search_parts(settings))
        for path in args.file or DEFAULT_FILES:
            results += run_checks(check_ids(read_yaml(path)), tools.query_metric, set(args.only or []) or None,
                                  _retrieval(tools, args.k) if args.retrieval else None)
    for r in results:
        print(_line(r))
    counts = count_states(results)
    print("\n" + ", ".join(f"{state} {n}" for state, n in counts.items()))
    for state, note in NOTES.items():
        if state in counts:
            print(note)
    return 0 if set(counts) <= OK_STATES else 1


def _retrieval(tools: RetrievalTools, k: int) -> RetrievalCheck:
    return RetrievalCheck(search=lambda question, day: tools.search_documents(question, k, as_of=day),
                          status=tools.passages.legal_status,
                          loaded=lambda number: bool(tools.passages.loaded_numbers([number])))


def _line(r: dict[str, Any]) -> str:
    line = f"{r['state']:10} {r['id']:7} {r['label']}"
    if r["state"] in ("PASS", "DIFF") and "expected" in r:
        line += f"  expected {r['expected']:,.0f} got {r['got']:,.0f}"
        if r.get("preliminary"):
            line += " (preliminary)"
    for key in ("found", "missing", "not_loaded", "stale"):
        if r.get(key):
            line += f"  {key}: {', '.join(r[key])}"
    return line
