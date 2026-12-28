"""One evidence row: what it supports, where it came from, and how it may be cited."""
from __future__ import annotations

import re
from typing import Any

from mi.retrieval.application.ports import EvidenceReader
from mi.shared.domain.documents import is_file_address


def get_evidence(reader: EvidenceReader, evidence_id: str) -> dict[str, Any] | None:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", evidence_id or ""):
        return None
    evidence = reader.evidence(evidence_id)
    if evidence is None:
        return None
    if not evidence["may_quote"]:
        evidence["quote_excerpt"] = None
    evidence["target"] = reader.target(evidence["kind"], evidence["target_id"])
    evidence["citation"] = _citation(evidence)
    return evidence


def _citation(evidence: dict[str, Any]) -> str:
    if evidence["kind"] == "raw_asset":                # a page from the web
        return f"{evidence['origin_publisher']}, {evidence['origin_title']}, {evidence['source_url']}, " \
               f"xem ngày {str(evidence['retrieved_at'])[:10]}"
    target, locator = evidence["target"], evidence["locator"] or {}
    title = target.get("title") or evidence["dataset_name"]
    if target.get("doc_number"):
        title = f"{title} (số {target['doc_number']})"
    page = locator.get("page") or locator.get("page_from")
    parts = [target.get("issuer") or evidence["publisher"], title, f"trang {page}" if page else None,
             evidence["origin_title"], None if is_file_address(evidence["source_url"]) else evidence["source_url"],
             f"truy cập {str(evidence['retrieved_at'])[:10]}"]
    return ", ".join(str(p) for p in parts if p)
