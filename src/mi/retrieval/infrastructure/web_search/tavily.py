"""Tavily's API (docs.tavily.com): search, and extract to read one page. An advanced search costs 2 credits and returns
passages of the pages; a basic one returns a summary, in which a number would no longer be the one on the page."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from mi.retrieval.application.ports import WebPage
from mi.retrieval.application.web import WebSearchRefused

ADDRESS = "https://api.tavily.com"
TIMEOUT_S = 30
PASSAGES = 3                          # of 500 characters each: as much of a page as may be read


class TavilySearcher:
    def __init__(self, api_key: str):
        self._api_key = api_key

    def search(self, query: str, domains: list[str], limit: int) -> list[WebPage]:
        found = self._results("search", query=query, include_domains=domains, max_results=limit,
                              search_depth="advanced", include_answer=False)
        return [WebPage(r["url"], r.get("title") or r["url"], r.get("content") or "") for r in found]

    def read(self, url: str, query: str) -> WebPage | None:
        """2 credits for up to 5 pages; advanced, because a basic one leaves out tables."""
        found = self._results("extract", urls=[url], query=query, chunks_per_source=PASSAGES, extract_depth="advanced")
        return next((WebPage(r["url"], r.get("title") or r["url"], r.get("raw_content") or "") for r in found), None)

    def _results(self, endpoint: str, **body: Any) -> list[dict[str, Any]]:
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        request = urllib.request.Request(f"{ADDRESS}/{endpoint}", data=json.dumps(body).encode(), method="POST",
                                         headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                return json.load(response)["results"]
        except urllib.error.HTTPError as exc:
            raise WebSearchRefused(f"Tavily trả lỗi HTTP {exc.code}") from None
        except (OSError, ValueError, KeyError) as exc:
            raise WebSearchRefused(f"không gọi được Tavily ({type(exc).__name__})") from None
