"""What the steps need from outside."""
from __future__ import annotations

from typing import Any, Protocol


class GatewayTools(Protocol):
    def call(self, tool: str, **args: Any) -> Any:
        """Run one tool of the Retrieval Gateway; the arguments and results are described in its MCP server."""
        ...
