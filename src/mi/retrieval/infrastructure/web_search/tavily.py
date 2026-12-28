"""Tavily's search API (docs.tavily.com). An advanced search costs 2 credits and returns passages of the pages; a basic
one returns a summary, in which a number would no longer be the one on the page."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from mi.retrieval.application.ports import WebPage
from mi.retrieval.application.web import WebSearchRefused

ADDRESS = "https://api.tavily.com/search"
TIMEOUT_S = 30


class TavilySearcher:
    def __init__(self, api_key: str):
        self._api_key = api_key

    def search(self, query: str, domains: list[str], limit: int) -> list[WebPage]:
        body = json.dumps({"query": query, "include_domains": domains, "max_results": limit, "search_depth": "advanced",
                           "include_answer": False}).encode()
        request = urllib.request.Request(ADDRESS, data=body, method="POST", headers={
            "Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                found = json.load(response)["results"]
        except urllib.error.HTTPError as exc:
            raise WebSearchRefused(f"Tavily trả lỗi HTTP {exc.code}") from None
        except (OSError, ValueError, KeyError) as exc:
            raise WebSearchRefused(f"không gọi được Tavily ({type(exc).__name__})") from None
        return [WebPage(r["url"], r.get("title") or r["url"], r.get("content") or "") for r in found]
