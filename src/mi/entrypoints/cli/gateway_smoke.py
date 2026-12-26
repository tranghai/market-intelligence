"""Try the gateway end to end through MCP, in one process.

  python -m mi gateway-smoke              # list_datasets, query_metric, get_evidence
  python -m mi gateway-smoke --search "quy tắc xuất xứ hàng dệt may"   # also search_documents

Uses the same .env as the server (MI_GATEWAY_DSN ...). Prints what an agent would get back."""
from __future__ import annotations

import argparse
import asyncio
import json

from mcp.shared.memory import create_connected_server_and_client_session

from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.mcp_server.server import build_server
from mi.entrypoints.settings import Settings


def _show(title: str, result: object) -> object:
    # A list comes back as one content block per item; structuredContent holds all of it.
    whole = getattr(result, "structuredContent", None)
    if isinstance(whole, dict) and set(whole) == {"result"}:
        data = whole["result"]
    else:
        data = json.loads(result.content[0].text) if result.content and not result.isError else None
    print(f"\n== {title}{'  (ERROR)' if result.isError else ''}")
    print(json.dumps(data, ensure_ascii=False, indent=1, default=str)[:3000] if data is not None else "(empty)")
    return data


async def _try_tools(settings: Settings, search: str | None) -> None:
    async with create_connected_server_and_client_session(build_server(Gateway(settings))) as c:
        tools = sorted(t.name for t in (await c.list_tools()).tools)
        print("tools:", ", ".join(tools))
        datasets = _show("list_datasets", await c.call_tool("list_datasets", {}))
        print("usable datasets:", len(datasets or []))
        top = _show("query_metric: top markets 2025, all goods", await c.call_tool("query_metric", {
            "commodity": ["TOTAL"], "frequency": "Y", "period_from": "2025-01-01", "period_to": "2025-12-31",
            "dataset": "VN_CUSTOMS_TRADE_MONTHLY", "limit": 200}))
        partners = [r for r in (top or {}).get("rows", []) if r.get("partner") != "WLD"]
        rows = sorted(partners, key=lambda r: -(r.get("value_usd") or 0))[:8]
        for r in rows:
            print(f"  {r['partner']:4} {r['value_usd'] / 1e9:8.2f} tỷ USD  evidence {r['evidence_id']}")
        every = (top or {}).get("rows", [])
        print(f"rows with evidence: {sum(1 for r in every if r.get('evidence_id'))}/{len(every)}")
        ev_id = next((r["evidence_id"] for r in rows if r.get("evidence_id")), None)
        if ev_id:
            _show("get_evidence " + ev_id, await c.call_tool("get_evidence", {"evidence_id": ev_id}))
        if search:
            _show("search_documents", await c.call_tool("search_documents", {"query": search, "k": 3}))


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--search", help="also run search_documents (needs the embed extra and Qdrant)")


def run(args: argparse.Namespace, settings: Settings) -> int:
    asyncio.run(_try_tools(settings, args.search))
    return 0
