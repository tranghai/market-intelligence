"""Retrieval Gateway as an MCP server (stdio). Draft by Claude, 2026-12-22.

  python -m mi.gateway                    # stdio, for an agent or a desktop client
  npx @modelcontextprotocol/inspector python -m mi.gateway     # try the tools by hand

Agents read data only through these four tools (docs/architecture.md). Settings from .env:
  MI_GATEWAY_DSN        login that acts as mi_app, so row-level security applies
                        (e.g. "host=localhost dbname=mi user=mi_app_login password=...")
  MI_TENANT_ID          tenant whose private rows are visible besides shared data (empty: shared only)
  MI_GATEWAY_MAX_CALLS  tool calls allowed per server process (default 200), a simple budget
  MI_QDRANT_URL, MI_QDRANT_COLLECTION, MI_EMBEDDER   for search_documents
Each call is written to ops.audit_events (tool, arguments, rows returned, milliseconds).
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

from mcp.server.fastmcp import FastMCP

from mi.env import load_dotenv
from mi.gateway import tools

load_dotenv(".env")


class Budget:
    def __init__(self, limit: int) -> None:
        self.limit, self.used = limit, 0

    def take(self) -> None:
        if self.used >= self.limit:
            raise RuntimeError(f"tool budget used up ({self.limit} calls); start a new session")
        self.used += 1


_state: dict[str, Any] = {}


def _connect() -> Any:
    import psycopg

    dsn = os.environ.get("MI_GATEWAY_DSN")
    if not dsn:
        raise RuntimeError("MI_GATEWAY_DSN is not set: the gateway connects as a login that acts as mi_app")
    conn = psycopg.connect(dsn, autocommit=True)
    conn.execute("SELECT set_config('app.tenant_id', %s, false)", (os.environ.get("MI_TENANT_ID", ""),))
    return conn


def _conn() -> Any:
    c = _state.get("conn")
    if c is None or c.closed:
        c = _state["conn"] = _connect()
    return c


def _search_parts() -> tuple[Any, str, Any]:
    if "search" not in _state:
        from mi.docs.embed import get_embedder
        from mi.docs.index import qdrant_client
        _state["search"] = (qdrant_client(), os.environ.get("MI_QDRANT_COLLECTION", "mi_chunks"), get_embedder())
    return _state["search"]


def _call(name: str, args: dict[str, Any], fn: Any) -> Any:
    _state.setdefault("budget", Budget(int(os.environ.get("MI_GATEWAY_MAX_CALLS", "200")))).take()
    t0 = time.monotonic()
    result = fn()
    rows = (result.get("row_count") if isinstance(result, dict) and "row_count" in result
            else len(result) if isinstance(result, list) else int(result is not None))
    conn = _conn()
    try:
        with conn.transaction():   # a savepoint when the caller holds a transaction
            conn.execute("""INSERT INTO ops.audit_events (tenant_id, actor, action, object_type, detail)
                            VALUES (core.current_tenant(), 'agent:gateway', 'tool_call', %s, %s)""",
                         (name, json.dumps({"args": args, "rows": rows,
                                            "ms": round((time.monotonic() - t0) * 1000)}, default=str)))
    except Exception:   # the audit row must never hide the answer
        pass
    return result


def build_server(conn_factory: Any = None, search_parts: Any = None) -> FastMCP:
    """conn_factory and search_parts replace the database and Qdrant connections in tests."""
    if conn_factory:
        _state["conn"] = conn_factory()
    if search_parts:
        _state["search"] = search_parts
    mcp = FastMCP("mi-retrieval-gateway")

    @mcp.tool()
    def list_datasets(topic: str | None = None) -> list[dict[str, Any]]:
        """Datasets you may use now: what each covers (periods, documents), its publisher, and how it may be
        quoted and cited. topic filters by words in the code, name or description (e.g. "customs", "FTA")."""
        return _call("list_datasets", {"topic": topic}, lambda: tools.list_datasets(_conn(), topic))

    @mcp.tool()
    def query_metric(metric: str = "trade", partner: list[str] | None = None, commodity: list[str] | None = None,
                     flow: str = "X", period_from: str | None = None, period_to: str | None = None,
                     frequency: str | None = None, dataset: str | None = None, dimensions: Any = None,
                     geo: str | None = None, limit: int = 100, reporter: str = "VNM") -> dict[str, Any]:
        """Numbers with release date, preliminary flag and evidence_id.
        metric "trade": Viet Nam's trade flows: flow X exports (FOB), flow M imports (CIF). For the partner's
        own record of the same trade, set reporter to its ISO3 and partner VNM: flow M is what it imported
        from Viet Nam (CIF), flow X what it exported to Viet Nam (FOB).
        partner: ISO3 codes or WLD; commodity: Customs group codes (COFFEE, SEAFOOD, TEXTILES ...),
        HS codes, or TOTAL; flow X or M; frequency Y, M or H; period_from/period_to as YYYY-MM-DD. dimensions: omit for plain values, {"ytd_months": n} for
        year to date, {"ownership": "fdi"} for the FDI share, "any" for all. Any other metric is an
        indicator code (e.g. MERCH_EXPORT_VALUE_WDI) for geo (default VNM). At most 200 rows."""
        args = {k: v for k, v in locals().items()}
        return _call("query_metric", args, lambda: tools.query_metric(
            _conn(), metric, partner=partner, commodity=commodity, flow=flow, period_from=period_from,
            period_to=period_to, frequency=frequency, dataset=dataset, dimensions=dimensions, geo=geo,
            limit=limit, reporter=reporter))

    @mcp.tool()
    def search_documents(query: str, k: int = 5, dataset: str | None = None, as_of: str | None = None,
                         include_expired: bool = False, agreement: str | None = None) -> list[dict[str, Any]]:
        """Passages from approved documents (FTA texts, rules of origin, news excerpts) for a question, with
        title, pages, section, url and evidence_id. Quote a passage only where may_quote is true.
        Legal texts come with doc_number and legal_status on the day as_of (YYYY-MM-DD, default today):
        in_force, not_yet, expired, or unknown. Repealed texts are left out unless include_expired;
        say which text applies on which date, and name repealed_by / amended_by when they matter.
        agreement: EVFTA, CPTPP, RCEP or UKVFTA keeps the search to its texts; a question that names
        agreements is searched one agreement at a time without it. Up to 2 extra hits have related set:
        texts that amend or are amended by a hit; read them before stating the rule."""
        def run() -> list[dict[str, Any]]:
            client, collection, embedder = _search_parts()
            return tools.search_documents(_conn(), client, collection, embedder, query, k, dataset,
                                          os.environ.get("MI_TENANT_ID") or None, as_of, include_expired, agreement)
        return _call("search_documents", {"query": query, "k": k, "dataset": dataset, "as_of": as_of,
                                          "include_expired": include_expired, "agreement": agreement}, run)

    @mcp.tool()
    def get_evidence(evidence_id: str) -> dict[str, Any] | None:
        """One evidence row: the number or passage it supports, its source, locator (page, row, chars),
        the quote where quoting is allowed, and a ready citation line."""
        return _call("get_evidence", {"evidence_id": evidence_id}, lambda: tools.get_evidence(_conn(), evidence_id))

    return mcp


def main() -> None:
    build_server().run(transport="stdio")
