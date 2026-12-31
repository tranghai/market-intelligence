"""What one agent may use, as its file in config/agents says."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentManifest:
    name: str
    model_role: str                   # a role of the models in .env, such as worker
    tools: list[str]                  # of the gateway
    max_tool_calls: int               # for one question, as is the next
    max_tokens: int                   # read and written
