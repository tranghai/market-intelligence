"""Holds every model call of an agent to its policy, also those that LangChain makes inside an agent of its own."""
from __future__ import annotations

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from mi.harness.application.policy import Policy


class PolicyGuard(BaseCallbackHandler):
    raise_error = True                # LangChain would otherwise only log what is raised here

    def __init__(self, policy: Policy):
        self._policy = policy

    def on_chat_model_start(self, *_: Any, **__: Any) -> None:
        self._policy.start_model()

    def on_llm_end(self, response: LLMResult, **_: Any) -> None:
        """A tool that was not offered is never run: LangChain knows only those offered. Asking for one that the agent
        may not use is reported, because a text that gives orders to the model may be behind it."""
        message = response.generations[0][0].message
        self._policy.add_tokens((message.usage_metadata or {}).get("total_tokens", 0))
        for call in message.tool_calls:
            self._policy.allows(call["name"])
