"""Load registry/legal_register.yaml into doc.legal_register and doc.legal_relations, then show
which texts are in force. Draft by Claude, 2026-12-22.

  python -m mi.docs.legal_register                       # load and show status today
  python -m mi.docs.legal_register --as-of 2026-01-01    # status on another day
  python -m mi.docs.legal_register --check-only          # show status, change nothing

Runs as MI_INGEST_DSN. Running it again with the same file changes nothing. A text removed
from the file stays in the table (a register keeps history); its relations listed in the
file are replaced each run.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from mi.env import load_dotenv

DEFAULT_FILE = Path(__file__).resolve().parents[3] / "registry" / "legal_register.yaml"
DOC_NUMBER = re.compile(r"^\d{1,4}/\d{4}/[A-ZĐ]{2,}(?:-[A-ZĐ]{2,})+$")
RELATIONS = {"amends", "repeals", "corrects", "consolidates"}
FIELDS = ("title", "agreement", "issuer", "issued_on", "effective_from", "effective_to", "source_url", "note")


def read(path: str | Path) -> list[dict[str, Any]]:
    texts = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}).get("texts") or []
    seen: set[str] = set()
    for t in texts:
        n = t.get("doc_number", "")
        if not DOC_NUMBER.match(n):
            raise ValueError(f"bad doc_number {n!r}")
        if n in seen:
            raise ValueError(f"{n} listed twice")
        seen.add(n)
        if not t.get("title"):
            raise ValueError(f"{n}: title missing")
        for d in ("issued_on", "effective_from", "effective_to"):
            if t.get(d) is not None and not isinstance(t[d], date):
                raise ValueError(f"{n}: {d} must be a date like 2026-05-10")
        for r in t.get("relations") or []:
            if r.get("relation") not in RELATIONS or not DOC_NUMBER.match(r.get("to_doc", "")):
                raise ValueError(f"{n}: bad relation {r}")
    return texts


def load(conn: Any, texts: list[dict[str, Any]]) -> dict[str, int]:
    """Upsert the texts and replace their relations, in the caller's transaction."""
    out = {"texts": 0, "relations": 0}
    for t in texts:
        vals = [t.get(f) for f in FIELDS]
        conn.execute(
            f"""INSERT INTO doc.legal_register (doc_number, {', '.join(FIELDS)}) VALUES (%s{', %s' * len(FIELDS)})
                ON CONFLICT (doc_number) DO UPDATE SET {', '.join(f'{f} = EXCLUDED.{f}' for f in FIELDS)},
                  updated_at = now()
                WHERE ({', '.join(f'doc.legal_register.{f}' for f in FIELDS)})
                      IS DISTINCT FROM ({', '.join(f'EXCLUDED.{f}' for f in FIELDS)})""",
            [t["doc_number"], *vals])
        out["texts"] += 1
    for t in texts:
        conn.execute("DELETE FROM doc.legal_relations WHERE from_doc = %s", (t["doc_number"],))
        for r in t.get("relations") or []:
            conn.execute("""INSERT INTO doc.legal_relations (from_doc, relation, to_doc, effective_on, note)
                            VALUES (%s, %s, %s, %s, %s)""",
                         (t["doc_number"], r["relation"], r["to_doc"], r.get("effective_on"), r.get("note")))
            out["relations"] += 1
    return out


def status(conn: Any, as_of: date) -> list[tuple]:
    return conn.execute(
        """SELECT s.agreement, s.doc_number, doc.legal_status(s.doc_number, %s) AS status, s.effective_from,
                  s.in_force_until, array_to_string(s.repealed_by, ', '), array_to_string(s.amended_by, ', '),
                  (SELECT count(*) FROM doc.documents x WHERE x.doc_number = s.doc_number) AS loaded
           FROM doc.v_legal_status s ORDER BY s.agreement, s.effective_from NULLS LAST, s.doc_number""",
        (as_of,)).fetchall()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default=str(DEFAULT_FILE))
    ap.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args(argv)
    load_dotenv(".env")
    import psycopg

    dsn = os.environ.get("MI_INGEST_DSN") or f"dbname={os.environ.get('MI_DB', 'mi')}"
    with psycopg.connect(dsn) as conn:
        if not args.check_only:
            n = load(conn, read(args.file))
            conn.commit()
            print(f"register: {n['texts']} texts, {n['relations']} relations")
        rows = status(conn, args.as_of)
    print(f"\nstatus on {args.as_of}:")
    for agr, num, st, frm, until, rep, am, loaded in rows:
        line = f"  {agr or '-':7} {num:16} {st:9} from {frm or '?'}"
        if until:
            line += f" until {until}"
        if rep:
            line += f"  repealed by {rep}"
        if am:
            line += f"  amended by {am}"
        line += "  [loaded]" if loaded else "  [not loaded]"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
