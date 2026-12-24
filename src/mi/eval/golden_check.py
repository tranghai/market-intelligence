"""Check a golden set's expected numbers against the database, through the gateway's query_metric.
Draft by Claude, 2026-12-22.

  python -m mi.eval.golden_check                         # export numbers + FTA files
  python -m mi.eval.golden_check --retrieval             # also search each FTA question (needs Qdrant)
  python -m mi.eval.golden_check --file other.yaml --only EXP-03

Connects like the gateway (MI_GATEWAY_DSN, as mi_app), so a number only counts when an agent could
read it too: a dataset that is not approved shows as missing. Exit code 0 when every check passes.

A question with expected_doc_numbers (the FTA file) is a retrieval check: its question goes through
search_documents as of its as_of day, and every expected text in force that day must be among the
hits. Texts repealed by then only document the answer. A text not loaded yet shows as NOT_LOADED.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable

import yaml

GOLDEN_DIR = Path(__file__).resolve().parents[3] / "evals" / "golden"
DEFAULT_FILE = GOLDEN_DIR / "export_w1.yaml"
FTA_FILE = GOLDEN_DIR / "fta_w1.yaml"
OK_STATES = {"PASS", "PENDING", "SKIPPED", "MANUAL"}


def load(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    ids = [q["id"] for q in data["questions"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate question ids")
    return data


def _iso(v: Any) -> str:
    return v.isoformat() if isinstance(v, date) else str(v)


def query_args(check: dict[str, Any]) -> dict[str, Any]:
    """query_metric arguments for one check."""
    return {"partner": check["partner"], "commodity": str(check["commodity"]), "flow": check.get("flow", "X"),
            "reporter": check.get("reporter", "VNM"), "dataset": check["dataset"],
            "frequency": check.get("frequency"), "period_from": _iso(check["start"]),
            "period_to": _iso(check["end"]), "dimensions": check.get("dimensions") or None, "limit": 50}


def judge(check: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """PASS, DIFF or MISSING for one check, given the rows query_metric returned."""
    dims = check.get("dimensions") or {}
    hits = [r for r in rows if _iso(r["period_start"]) == _iso(check["start"])
            and _iso(r["period_end"]) == _iso(check["end"]) and (r.get("dimensions") or {}) == dims]
    if not hits:
        return {"state": "MISSING", "got": None, "evidence_id": None}
    row = hits[0]
    tol = float(check.get("tol", 0.0005))
    got = float(row["value_usd"]) if row["value_usd"] is not None else None
    ok = got is not None and abs(got - float(check["usd"])) <= tol * abs(float(check["usd"]))
    if ok and "kg" in check:
        kg = row.get("net_weight_kg")
        ok = kg is not None and abs(float(kg) - float(check["kg"])) <= tol * float(check["kg"])
    return {"state": "PASS" if ok else "DIFF", "got": got, "kg": row.get("net_weight_kg"),
            "preliminary": row.get("is_preliminary"), "evidence_id": row.get("evidence_id")}


def judge_retrieval(q: dict[str, Any], hits: list[dict[str, Any]], status: Callable[[str, str], str],
                    loaded: Callable[[str], bool]) -> dict[str, Any]:
    """PASS when every expected text in force on as_of is among the hits."""
    day = _iso(q["as_of"])
    required = [d for d in q["expected_doc_numbers"] if status(d, day) in ("in_force", "unknown")]
    not_loaded = [d for d in required if not loaded(d)]
    found_numbers = {h.get("doc_number") for h in hits}
    wanted = [d for d in required if d not in not_loaded]
    found = [d for d in wanted if d in found_numbers]
    missing = [d for d in wanted if d not in found_numbers]
    stale = sorted({h["doc_number"] for h in hits if h.get("legal_status") in ("expired", "not_yet")})
    if not wanted:
        state = "NOT_LOADED"
    elif missing:
        state = "PARTIAL" if found else "MISS"
    else:
        state = "PASS" if not not_loaded else "PARTIAL"
    return {"state": state, "found": found, "missing": missing, "not_loaded": not_loaded, "stale": stale,
            "label": f"retrieval as of {day}"}


def run(data: dict[str, Any], query: Callable[..., dict[str, Any]], only: set[str] | None = None,
        search: Callable[[str, str], list[dict[str, Any]]] | None = None,
        status: Callable[[str, str], str] | None = None,
        loaded: Callable[[str], bool] | None = None) -> list[dict[str, Any]]:
    results = []
    for q in data["questions"]:
        if only and q["id"] not in only:
            continue
        if q.get("pending"):
            results.append({"id": q["id"], "state": "PENDING", "label": q["pending"]})
            continue
        for check in q.get("checks", []):
            res = judge(check, query(**query_args(check)).get("rows", []))
            label = f"{check['dataset']} {check.get('reporter', 'VNM')}->{check['partner']} {check['commodity']} " \
                    f"{_iso(check['start'])}..{_iso(check['end'])} {check.get('dimensions') or ''}".rstrip()
            results.append({"id": q["id"], "label": label, "expected": check["usd"], **res})
        if "expected_doc_numbers" in q:
            if not q["expected_doc_numbers"]:
                results.append({"id": q["id"], "state": "MANUAL", "label": "no source expected: judge the answer"})
            elif search is None or status is None or loaded is None:
                results.append({"id": q["id"], "state": "SKIPPED", "label": "retrieval (run with --retrieval)"})
            else:
                hits = search(q["question"], _iso(q["as_of"]))
                results.append({"id": q["id"], **judge_retrieval(q, hits, status, loaded)})
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", action="append", help="golden set file (repeatable; default: export and FTA)")
    ap.add_argument("--only", action="append", help="question id, e.g. EXP-03 (repeatable)")
    ap.add_argument("--retrieval", action="store_true", help="search FTA questions (needs Qdrant and the embedder)")
    ap.add_argument("--k", type=int, default=8, help="hits per retrieval search")
    args = ap.parse_args(argv)
    try:
        from mi.gateway import server, tools   # loads .env and connects as the gateway does
    except ModuleNotFoundError as exc:
        print(f"DỪNG: thiếu gói Python '{exc.name}'. Chạy ở thư mục repo: python -m pip install -e .")
        return 1
    conn = server._connect()
    search = status = loaded = None
    if args.retrieval:
        client, collection, embedder = server._search_parts()
        search = lambda question, day: tools.search_documents(  # noqa: E731
            conn, client, collection, embedder, question, k=args.k, as_of=day)
        status = lambda num, day: conn.execute("SELECT doc.legal_status(%s, %s::date)",  # noqa: E731
                                               (num, day)).fetchone()[0]
        loaded = lambda num: conn.execute("SELECT EXISTS (SELECT 1 FROM doc.documents WHERE doc_number = %s)",  # noqa: E731
                                          (num,)).fetchone()[0]
    results = []
    for f in args.file or [str(DEFAULT_FILE), str(FTA_FILE)]:
        results += run(load(f), lambda **kw: tools.query_metric(conn, "trade", **kw), set(args.only or []) or None,
                       search, status, loaded)
    counts: dict[str, int] = {}
    for r in results:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
        line = f"{r['state']:10} {r['id']:7} {r['label']}"
        if r["state"] in ("PASS", "DIFF") and "expected" in r:
            line += f"  expected {r['expected']:,.0f} got {r['got']:,.0f}"
            if r.get("preliminary"):
                line += " (preliminary)"
        for key in ("found", "missing", "not_loaded", "stale"):
            if r.get(key):
                line += f"  {key}: {', '.join(r[key])}"
        print(line)
    print("\n" + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if counts.get("MISSING"):
        print("MISSING: no such row an agent can read. Either the file was not loaded, or the dataset "
              "is not approved (catalog.can_fetch).")
    if counts.get("NOT_LOADED"):
        print("NOT_LOADED: the legal text is in the register but no document with that number is loaded yet.")
    return 0 if set(counts) <= OK_STATES else 1


if __name__ == "__main__":
    sys.exit(main())
