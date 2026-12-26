"""Run the Retrieval Gateway as an MCP server on stdio, for an agent or a desktop client.

Settings from .env:
  MI_GATEWAY_DSN        login that acts as mi_app, so row-level security applies
                        (e.g. "host=localhost dbname=mi user=mi_app_login password=...")
  MI_TENANT_ID          tenant whose private rows are visible besides shared data (empty: shared only)
  MI_GATEWAY_MAX_CALLS  tool calls allowed per server process (default 200), a simple budget
  MI_QDRANT_URL, MI_QDRANT_COLLECTION, MI_EMBEDDER   for search_documents
Each call is written to ops.audit_events (tool, arguments, rows returned, milliseconds)."""
from __future__ import annotations

import argparse

from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.mcp_server.server import build_server
from mi.entrypoints.settings import Settings


def add_arguments(parser: argparse.ArgumentParser) -> None:
    pass


def run(args: argparse.Namespace, settings: Settings) -> int:
    build_server(Gateway(settings)).run(transport="stdio")
    return 0
