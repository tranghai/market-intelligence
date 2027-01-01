"""The gateway as agents reach it: in this process, or as a server of its own through MCP. MI_GATEWAY chooses."""
from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import replace
from functools import cache

from mi.entrypoints import bootstrap
from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.settings import REPO_ROOT, Settings
from mi.harness.application.ports import GatewayTools
from mi.harness.infrastructure.mcp.gateway_client import McpGateway

SERVER_MAX_CALLS = 5000


def gateway_for_agents(settings: Settings, max_calls: int, search: bootstrap.SearchParts | None) -> GatewayTools:
    """max_calls, search: of a gateway in this process. A server counts and loads for itself."""
    if settings.gateway_over_mcp:
        return _one_server(tuple(settings.env.items()))
    return Gateway(replace(settings, gateway_max_calls=max_calls), search=search)


@cache
def _one_server(env: tuple[tuple[str, str], ...]) -> McpGateway:
    """For the whole process, so that the embedding model loads once. Each agent still has the budget of its manifest;
    the limit of the server only stops a program that runs away."""
    return gateway_server(dict(env) | {"MI_GATEWAY_MAX_CALLS": str(SERVER_MAX_CALLS)})


def gateway_server(env: Mapping[str, str]) -> McpGateway:
    """python -m mi gateway with these settings."""
    return McpGateway([sys.executable, "-m", "mi", "gateway"], REPO_ROOT, env)
