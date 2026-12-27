"""Load registry/legal_register.yaml into the database, then show which texts are in force.

  python -m mi legal-register                       # load and show status today
  python -m mi legal-register --as-of 2026-01-01    # status on another day
  python -m mi legal-register --check-only          # show status, change nothing

Running it again with the same file changes nothing."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from mi.data_pipeline.application.legal_register import load_register
from mi.data_pipeline.application.ports.documents import RegisterStatus
from mi.data_pipeline.infrastructure.postgres.connection import connect_ingest
from mi.data_pipeline.infrastructure.postgres.legal_register import PostgresLegalRegister
from mi.entrypoints.settings import REGISTRY_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--file", type=Path, default=REGISTRY_DIR / "legal_register.yaml")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--check-only", action="store_true")


def run(args: argparse.Namespace, settings: Settings) -> int:
    with connect_ingest(settings.ingest_dsn) as conn:
        register = PostgresLegalRegister(conn)
        if not args.check_only:
            texts, relations = load_register(register, read_yaml(args.file).get("texts") or [])
            print(f"register: {texts} texts, {relations} relations")
        rows = register.status(args.as_of)
    print(f"\nstatus on {args.as_of}:")
    for row in rows:
        print(f"  {_line(row)}")
    return 0


def _line(s: RegisterStatus) -> str:
    line = f"{s.agreement or '-':7} {s.doc_number:16} {s.status:9} from {s.effective_from or '?'}"
    if s.in_force_until:
        line += f" until {s.in_force_until}"
    if s.repealed_by:
        line += f"  repealed by {s.repealed_by}"
    if s.amended_by:
        line += f"  amended by {s.amended_by}"
    return line + ("  [loaded]" if s.documents_loaded else "  [not loaded]")
