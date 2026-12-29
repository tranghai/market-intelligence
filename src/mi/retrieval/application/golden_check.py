"""Check a golden set's expected answers against what an agent can read.

A question with checks is about numbers: each check is one query_metric call, for a trade flow, or for an
indicator when the check names one. A question with
expected_doc_numbers is a retrieval check: its question goes through search_documents as of its as_of day, and
every expected text in force that day must be among the hits. Texts repealed by then only document the answer. A
text not loaded yet shows as NOT_LOADED."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from mi.retrieval.application.tools import RetrievalTools
from mi.shared.domain.legal import NOT_IN_FORCE

OK_STATES = {"PASS", "PENDING", "SKIPPED", "MANUAL"}


@dataclass
class RetrievalCheck:
    """What retrieval questions need."""
    search: Callable[[str, str], list[dict[str, Any]]]      # (question, day) -> hits
    status: Callable[[str, str], str]                       # (doc_number, day) -> legal status
    loaded: Callable[[str], bool]

    @classmethod
    def of(cls, tools: RetrievalTools, k: int) -> RetrievalCheck:
        return cls(search=lambda question, day: tools.search_documents(question, k, as_of=day),
                   status=tools.passages.legal_status,
                   loaded=lambda number: bool(tools.passages.loaded_numbers([number])))


def check_ids(data: dict[str, Any]) -> dict[str, Any]:
    ids = [q["id"] for q in data["questions"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate question ids")
    return data


def _iso(v: Any) -> str:
    return v.isoformat() if isinstance(v, date) else str(v)


def query_args(check: dict[str, Any]) -> dict[str, Any]:
    """query_metric arguments for one check."""
    if "indicator" in check:
        return {"metric": check["indicator"], "geo": check.get("geo", "VNM"), "dataset": check["dataset"],
                "period_from": _iso(check["start"]), "period_to": _iso(check["end"]), "limit": 50}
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
    value, expected = row["value" if "indicator" in check else "value_usd"], float(_expected(check))
    got = float(value) if value is not None else None
    ok = got is not None and abs(got - expected) <= tol * abs(expected)
    if ok and "kg" in check:
        kg = row.get("net_weight_kg")
        ok = kg is not None and abs(float(kg) - float(check["kg"])) <= tol * float(check["kg"])
    return {"state": "PASS" if ok else "DIFF", "got": got, "kg": row.get("net_weight_kg"),
            "preliminary": row.get("is_preliminary"), "evidence_id": row.get("evidence_id")}


def _expected(check: dict[str, Any]) -> float:
    return check["value"] if "indicator" in check else check["usd"]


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
    stale = sorted({h["doc_number"] for h in hits if h.get("legal_status") in NOT_IN_FORCE})
    if not wanted:
        state = "NOT_LOADED"
    elif missing:
        state = "PARTIAL" if found else "MISS"
    else:
        state = "PASS" if not not_loaded else "PARTIAL"
    return {"state": state, "found": found, "missing": missing, "not_loaded": not_loaded, "stale": stale,
            "label": f"retrieval as of {day}"}


def run(data: dict[str, Any], query: Callable[..., dict[str, Any]], only: set[str] | None = None,
        retrieval: RetrievalCheck | None = None) -> list[dict[str, Any]]:
    """One result per check. query: query_metric for trade flows."""
    results = []
    for q in data["questions"]:
        if only and q["id"] not in only:
            continue
        if q.get("pending"):
            results.append({"id": q["id"], "state": "PENDING", "label": q["pending"]})
            continue
        for check in q.get("checks", []):
            rows = query(**query_args(check)).get("rows", [])
            results.append({"id": q["id"], "label": _label(check), "expected": _expected(check), **judge(check, rows)})
        if "expected_doc_numbers" in q:
            results.append({"id": q["id"], **_run_retrieval(q, retrieval)})
    return results


def _label(check: dict[str, Any]) -> str:
    if "indicator" in check:
        return (f"{check['dataset']} {check['indicator']} {check.get('geo', 'VNM')} "
                f"{_iso(check['start'])}..{_iso(check['end'])}")
    return (f"{check['dataset']} {check.get('reporter', 'VNM')}->{check['partner']} {check['commodity']} "
            f"{_iso(check['start'])}..{_iso(check['end'])} {check.get('dimensions') or ''}").rstrip()


def _run_retrieval(q: dict[str, Any], retrieval: RetrievalCheck | None) -> dict[str, Any]:
    if not q["expected_doc_numbers"]:
        return {"state": "MANUAL", "label": "no source expected: judge the answer"}
    if retrieval is None:
        return {"state": "SKIPPED", "label": "retrieval (run with --retrieval)"}
    return judge_retrieval(q, retrieval.search(q["question"], _iso(q["as_of"])), retrieval.status, retrieval.loaded)


def count_states(results: list[dict[str, Any]]) -> dict[str, int]:
    return dict(sorted(Counter(r["state"] for r in results).items()))
