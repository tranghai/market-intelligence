"""Data sources and the HTTP client they are given."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol

from mi.data_pipeline.domain.access import AccessPolicy
from mi.data_pipeline.domain.ingestion import FetchContext, ParsedBatch, RawRecord


class PolicyBlocked(Exception):
    """The access policy does not allow this request (domain, robots.txt or daily cap)."""


class QuotaReached(PolicyBlocked):
    """The daily number of requests is used up; tomorrow it works again."""


class FetchFailed(Exception):
    def __init__(self, url: str, status: int | None, detail: str):
        super().__init__(f"{status} {detail} for {url}")
        self.url, self.status, self.detail = url, status, detail


@dataclass
class Response:
    url: str
    status: int
    body: bytes
    headers: dict[str, str]


class HttpClient(Protocol):
    used_today: int

    def get(self, url: str, headers: dict[str, str] | None = None) -> Response:
        """Raises PolicyBlocked or FetchFailed."""
        ...


class HttpClientFactory(Protocol):
    def __call__(self, policy: AccessPolicy, used_today: int) -> HttpClient: ...


class SourceConnector(Protocol):
    """One kind of source. It never decides whether a dataset may be fetched: the use case asks the catalog.
    A source that needs a key has a secret_ref such as "env:COMTRADE_API_KEY", used when the catalog names none.
    A source that gives its whole dataset every time has whole_list = True: what it leaves out is withdrawn."""

    def fetch(self, ctx: FetchContext, http: HttpClient) -> Iterator[RawRecord]:
        """Yield raw records newer than ctx.cursor. Every request goes through http, so the access policy applies."""
        ...

    def parse(self, record: RawRecord) -> ParsedBatch:
        """Turn one raw record into points or documents, without network or database."""
        ...

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        """Watermark for the next run. Re-fetch the last 2 to 3 periods: official sources revise them."""
        ...
