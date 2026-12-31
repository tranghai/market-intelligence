"""What one agent may do in one question: the tools and the budget in its manifest. The model proposes, this decides; a
breach is reported before it is refused."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mi.harness.application.ports import GatewayTools, ModelUnavailable
from mi.harness.domain.manifest import AgentManifest

Alarm = Callable[[str, dict[str, Any]], None]      # kind of ops.security_events, details


class ToolRefused(PermissionError):
    """The manifest of the agent does not list the tool."""


class OverBudget(ModelUnavailable):
    """The agent used up what it may spend on one question; what others have ready is still shown."""


class Policy:
    def __init__(self, manifest: AgentManifest, alarm: Alarm):
        self._manifest, self._alarm = manifest, alarm
        self._tool_calls = self._tokens = 0

    def allows(self, tool: str) -> bool:
        if tool in self._manifest.tools:
            return True
        self._alarm("allowlist_block", {"agent": self._manifest.name, "tool": tool})
        return False

    def start_tool(self, tool: str) -> None:
        """Raises ToolRefused or OverBudget."""
        if not self.allows(tool):
            raise ToolRefused(f"agent {self._manifest.name} may not call {tool}")
        self._stop_at("lượt gọi công cụ", self._tool_calls, self._manifest.max_tool_calls)
        self._tool_calls += 1

    def start_model(self) -> None:
        """Raises OverBudget. A call that has begun may still go over the limit; the next one does not begin."""
        self._stop_at("token", self._tokens, self._manifest.max_tokens)

    def add_tokens(self, tokens: int) -> None:
        self._tokens += tokens

    def _stop_at(self, unit: str, used: int, limit: int) -> None:
        if used >= limit:
            self._alarm("budget_pause", {"agent": self._manifest.name, "unit": unit, "used": used, "limit": limit})
            raise OverBudget(f"agent {self._manifest.name} đã dùng hết {limit} {unit} cho một câu hỏi")


class AllowedTools:
    """The gateway as one agent sees it."""

    def __init__(self, gateway: GatewayTools, policy: Policy):
        self._gateway, self._policy = gateway, policy

    def call(self, tool: str, **args: Any) -> Any:
        """Raises ToolRefused or OverBudget."""
        self._policy.start_tool(tool)
        return self._gateway.call(tool, **args)
