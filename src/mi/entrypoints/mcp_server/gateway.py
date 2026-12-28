"""One gateway session: its connection, its budget of tool calls, and a record of every call."""
from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from psycopg import Connection

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings
from mi.retrieval.application.ports import WebSearcher
from mi.retrieval.application.tools import RetrievalTools
from mi.retrieval.infrastructure.postgres.audit import record_tool_call


class Budget:
    def __init__(self, limit: int) -> None:
        self.limit, self.used = limit, 0

    def take(self) -> None:
        if self.used >= self.limit:
            raise RuntimeError(f"tool budget used up ({self.limit} calls); start a new session")
        self.used += 1


class Gateway:
    def __init__(self, settings: Settings, connect: Callable[[], Connection] | None = None,
                 search: bootstrap.SearchParts | None = None, web: WebSearcher | None = None):
        """connect, search and web replace the database, the index and the search engine in tests."""
        self.budget = Budget(settings.gateway_max_calls)
        self._tenant = settings.tenant_id
        self._connect = connect or (lambda: bootstrap.gateway_connection(settings))
        self._search = search or bootstrap.search_parts(settings)
        self._web = web or bootstrap.web_searcher(settings)
        self._open: Connection | None = None

    def _connection(self) -> Connection:
        if self._open is None or self._open.closed:
            self._open = self._connect()
        return self._open

    def call(self, tool: str, **args: Any) -> Any:
        """Run one of the RetrievalTools and write it to ops.audit_events."""
        self.budget.take()
        started = time.monotonic()
        conn = self._connection()
        tools: RetrievalTools = bootstrap.retrieval_tools(conn, self._search, self._tenant, self._web)
        result = getattr(tools, tool)(**args)
        with suppress(Exception):      # the audit row must never hide the answer
            record_tool_call(conn, tool, args, _row_count(result), round((time.monotonic() - started) * 1000))
        return result


def _row_count(result: Any) -> int:
    if isinstance(result, dict) and "row_count" in result:
        return result["row_count"]
    return len(result) if isinstance(result, list) else int(result is not None)
