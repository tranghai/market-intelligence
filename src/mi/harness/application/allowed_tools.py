"""The gateway as one agent sees it."""
from __future__ import annotations

from typing import Any

from mi.harness.application.ports import GatewayTools
from mi.harness.domain.manifest import AgentManifest


class ToolRefused(PermissionError):
    """The manifest of the agent does not list the tool."""


class AllowedTools:
    def __init__(self, gateway: GatewayTools, manifest: AgentManifest):
        self._gateway, self._manifest = gateway, manifest

    def call(self, tool: str, **args: Any) -> Any:
        """Raises ToolRefused."""
        if tool not in self._manifest.tools:
            raise ToolRefused(f"agent {self._manifest.name} may not call {tool}")
        return self._gateway.call(tool, **args)
