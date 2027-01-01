"""Pages from the web for a question the loaded data cannot answer.

The catalog decides whether the web may be searched, on which domains and how often a day. The address and
fingerprint of what comes back are kept as evidence before anyone reads it; the text itself is not kept."""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from mi.retrieval.application.ports import WebEvidence, WebPage, WebPolicy, WebSearcher

MAX_PAGES = 5
MAX_QUERY = 300


class WebSearchRefused(RuntimeError):
    """The catalog does not allow a search now, or the search engine failed. The message says what to do."""


def search_web(searcher: WebSearcher | None, evidence: WebEvidence, query: str) -> list[dict[str, Any]]:
    searcher, policy = _allowed(searcher, evidence)
    return _as_hits(evidence, policy, searcher.search(query[:MAX_QUERY], list(policy.domains), MAX_PAGES))


def read_web_page(searcher: WebSearcher | None, evidence: WebEvidence, url: str, query: str) -> list[dict[str, Any]]:
    """Empty when the page cannot be read. Counts as a search of the day."""
    searcher, policy = _allowed(searcher, evidence)
    if not _is_on(url, policy.domains):
        raise WebSearchRefused("trang không thuộc các tên miền đã duyệt")
    page = searcher.read(url, query[:MAX_QUERY])
    return _as_hits(evidence, policy, [page] if page else [])


def _allowed(searcher: WebSearcher | None, evidence: WebEvidence) -> tuple[WebSearcher, WebPolicy]:
    """What may be used now; the use is counted."""
    policy = evidence.policy()
    if policy is None:
        raise WebSearchRefused("nguồn WEB_SEARCH chưa được duyệt trong database")
    if searcher is None:
        raise WebSearchRefused("chưa có TAVILY_API_KEY trong .env")
    if policy.used_today >= policy.daily_quota:
        raise WebSearchRefused(f"đã dùng hết {policy.daily_quota} lượt tìm web hôm nay")
    evidence.record_search()
    return searcher, policy


def _as_hits(evidence: WebEvidence, policy: WebPolicy, pages: list[WebPage]) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return [_kept(evidence, WebPage(p.url, p.title, p.text[:policy.max_chars]), now) for p in pages
            if p.text.strip() and _is_on(p.url, policy.domains)]


def _kept(evidence: WebEvidence, page: WebPage, now: datetime) -> dict[str, Any]:
    digest = hashlib.sha256(f"{page.url}\n{page.text}".encode()).hexdigest()
    return {"evidence_id": evidence.keep(page, digest, now), "title": page.title, "url": page.url,
            "domain": urlsplit(page.url).hostname, "text": page.text, "retrieved_at": now.isoformat(),
            "reviewed": False}


def _is_on(url: str, domains: tuple[str, ...]) -> bool:
    """https, and the domain or a subdomain of it. The search engine is asked for the same, but not trusted with it."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == d or host.endswith(f".{d}") for d in domains)
