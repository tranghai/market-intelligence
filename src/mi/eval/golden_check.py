"""Check a golden set's expected numbers against the database, through the gateway's query_metric.
Draft by Claude, 2026-12-22.

  python -m mi.eval.golden_check                         # golden_set_export_w1.yaml
  python -m mi.eval.golden_check --file other.yaml --only EXP-03

Connects like the gateway (MI_GATEWAY_DSN, as mi_app), so a number only counts when an agent could
read it too: a dataset that is not approved shows as missing. Exit code 0 when every check passes.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable

import yaml

DEFAULT_FILE = Path(__file__).with_name("golden_set_export_w1.yaml")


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


def run(data: dict[str, Any], query: Callable[..., dict[str, Any]], only: set[str] | None = None) -> list[dict[str, Any]]:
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
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default=str(DEFAULT_FILE))
    ap.add_argument("--only", action="append", help="question id, e.g. EXP-03 (repeatable)")
    args = ap.parse_args(argv)
    from mi.gateway import server, tools   # loads .env and connects as the gateway does
    conn = server._connect()
    data = load(args.file)
    results = run(data, lambda **kw: tools.query_metric(conn, "trade", **kw), set(args.only or []) or None)
    counts: dict[str, int] = {}
    for r in results:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
        line = f"{r['state']:8} {r['id']:7} {r['label']}"
        if r["state"] in ("PASS", "DIFF"):
            line += f"  expected {r['expected']:,.0f} got {r['got']:,.0f}"
            if r.get("preliminary"):
                line += " (preliminary)"
        print(line)
    print("\n" + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if counts.get("MISSING"):
        print("MISSING: no such row an agent can read. Either the file was not loaded, or the dataset "
              "is not approved (catalog.can_fetch).")
    return 0 if set(counts) <= {"PASS", "PENDING"} else 1


if __name__ == "__main__":
    sys.exit(main())
