"""Reach the gateway the way agents do with MI_GATEWAY=mcp: a server of its own, MCP over stdio, the LangChain adapter.

  python -m mi mcp-check

Prints the tools a model would see, a call that works, two that are refused, what happens without a server, and how long
the same call takes directly and through MCP. Exit code 1 when one of them does not go as it should."""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from importlib.metadata import version
from statistics import median
from typing import Any

from mi.entrypoints.mcp_server.for_agents import gateway_server
from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.settings import REPO_ROOT, Settings
from mi.harness.application.ports import GatewayTools, GatewayUnavailable, ToolFailed
from mi.harness.infrastructure.mcp.gateway_client import McpGateway

TIMES = 20
QUESTION = {"text": "Xuất khẩu cà phê sang Đức"}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    pass


def run(args: argparse.Namespace, settings: Settings) -> int:
    print(", ".join(f"{p} {version(p)}" for p in ("mcp", "langchain-mcp-adapters", "langgraph")))
    gateway = gateway_server(settings.env)
    print("\nTool mà model thấy:")
    for name, tool in gateway.tools().items():
        print(f"  {name}({', '.join(tool.args)}): {tool.description.splitlines()[0]}")
    found = gateway.call("find_codes", **QUESTION)
    print(f"\nGọi đúng: find_codes {QUESTION}\n  {json.dumps(found, ensure_ascii=False)[:300]}")
    nowhere = McpGateway([sys.executable, "-c", "raise SystemExit(1)"], REPO_ROOT, settings.env)
    checks = [
        _fails("Sai kiểu tham số: find_codes(text=null)", ToolFailed, lambda: gateway.call("find_codes", text=None)),
        _fails("Tool không có: drop_table", ToolFailed, lambda: gateway.call("drop_table")),
        _fails("Server không chạy", GatewayUnavailable, lambda: nowhere.call("find_codes", **QUESTION))]
    direct = Gateway(replace(settings, gateway_max_calls=TIMES + 1))
    same = direct.call("find_codes", **QUESTION) == found
    print(f"\nCùng kết quả với gọi trực tiếp: {'đúng' if same else 'SAI'}")
    print(f"Một lần gọi, giữa {TIMES} lần: trực tiếp {_ms(direct):.1f} ms, qua MCP {_ms(gateway):.1f} ms")
    return 0 if all(checks) and same and found["commodities"] else 1


def _fails(what: str, expected: type[Exception], call: Callable[[], Any]) -> bool:
    try:
        call()
    except expected as exc:
        print(f"\n{what}\n  {type(exc).__name__}: {str(exc).splitlines()[0]}")
        return True
    print(f"\n{what}\n  SAI: không báo lỗi")
    return False


def _ms(gateway: GatewayTools) -> float:
    took = []
    for _ in range(TIMES):
        began = time.perf_counter()
        gateway.call("find_codes", **QUESTION)
        took.append((time.perf_counter() - began) * 1000)
    return median(took)
