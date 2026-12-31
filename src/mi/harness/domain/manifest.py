"""What one agent may use, as its file in config/agents says."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Label:
    """Something a question can be about, for an agent that covers several."""
    name: str
    covers: str                       # what belongs to it, in words for the model that reads the question


@dataclass(frozen=True)
class AgentManifest:
    name: str
    model_role: str                   # a role of the models in .env, such as worker
    tools: list[str]                  # of the gateway
    max_tool_calls: int               # for one question, as is the next
    max_tokens: int                   # read and written
    labels: Mapping[str, Label] = field(default_factory=dict)
