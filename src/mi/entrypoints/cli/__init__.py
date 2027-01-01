"""The commands: python -m mi <command> (python -m mi <command> --help for its options).

Each command is a module with add_arguments(parser) and run(args, settings) -> exit code; its docstring is the help."""
from __future__ import annotations

import argparse
import importlib
import sys

from mi.entrypoints.settings import Settings

COMMANDS = {
    "ingest": ("ingest", "fetch and load one or more datasets"),
    "customs-tables": ("customs_tables", "download and load the monthly Customs tables"),
    "legal-register": ("legal_register", "load the register of legal texts and show which are in force"),
    "index": ("index", "embed new document chunks and put them in Qdrant"),
    "check-documents": ("check_documents", "check that every text is in the database and in Qdrant"),
    "search": ("search", "search the documents the way an agent does"),
    "ask": ("ask", "ask a question in Vietnamese; a model writes, code checks every number"),
    "chat": ("chat", "ask one question after another; keeps every answer in the database"),
    "brief": ("brief", "write a market brief on a topic, its questions answered side by side"),
    "compare-parallel": ("compare_parallel", "time the questions of a brief side by side and one by one"),
    "trade": ("trade", "compare trade of a commodity between two years, with sources"),
    "route-check": ("route_check", "check which agents and industries a question is read for"),
    "agent-check": ("agent_check", "put the golden questions to the agent and grade the answers"),
    "cost": ("cost", "what a question costs and what a month of questions saves"),
    "ragas": ("ragas", "RAGAS scores for answers that agent-check kept"),
    "golden-check": ("golden_check", "check the golden sets against the database"),
    "compare-search": ("compare_search", "search the legal questions by meaning, by words and by both"),
    "gateway": ("gateway", "run the Retrieval Gateway (MCP over stdio)"),
    "gateway-smoke": ("gateway_smoke", "try the gateway end to end in one process"),
    "mcp-check": ("mcp_check", "reach the gateway as agents do through MCP, and try what can go wrong"),
}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in COMMANDS:
        print("usage: python -m mi <command> [options]\n\ncommands:")
        for name, (_, about) in COMMANDS.items():
            print(f"  {name:16} {about}")
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    name = argv[0]
    try:                                       # only the chosen command, so that it needs only its own packages
        command = importlib.import_module(f"{__name__}.{COMMANDS[name][0]}")
    except ModuleNotFoundError as exc:
        if (exc.name or "").partition(".")[0] == "mi":
            raise
        print(f"DỪNG: thiếu gói Python '{exc.name}'. Chạy ở thư mục repo: python -m pip install -e .")
        return 1
    parser = argparse.ArgumentParser(prog=f"python -m mi {name}", description=command.__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    command.add_arguments(parser)
    args = parser.parse_args(argv[1:])
    return command.run(args, Settings.load())
