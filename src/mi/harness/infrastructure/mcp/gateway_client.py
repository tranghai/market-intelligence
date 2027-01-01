"""GatewayTools on an MCP server in a process of its own, through the LangChain adapter for MCP.

The adapter only works in an event loop, and the agents do not have one: the session lives in a loop on one thread, and
every call is handed to it. The server answers calls one after the other."""
from __future__ import annotations

import asyncio
import atexit
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import Future
from contextvars import Context
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import StdioConnection
from langchain_mcp_adapters.tools import load_mcp_tools

from mi.harness.application.ports import GatewayUnavailable, ToolFailed
from mi.harness.infrastructure.time_limit import seconds_left

SERVER = "gateway"
START_S = 60
CALL_S = 120                          # the first search loads the embedding model
_PREFIX = "Error executing tool "


class McpGateway:
    def __init__(self, command: Sequence[str], cwd: Path, env: Mapping[str, str]):
        """command: starts the server, which speaks MCP over stdin and stdout. It starts with the first call."""
        self._connection = StdioConnection(transport="stdio", command=command[0], args=list(command[1:]), cwd=cwd,
                                           env=dict(env))
        self._session: _Session | None = None
        self._starting = threading.Lock()

    def tools(self) -> Mapping[str, BaseTool]:
        """By name, as the server describes them."""
        return self._open().tools

    def call(self, tool: str, **args: Any) -> Any:
        """Raises ToolFailed with what the server says, and GatewayUnavailable when it does not answer; the next call
        then starts it again."""
        session = self._open()
        if tool not in session.tools:
            raise ToolFailed(f"gateway has no tool {tool}")
        try:
            message = session.run(tool, args)
        except Exception as exc:       # noqa: BLE001 - whatever the transport raises, the server is gone
            self._drop(session)
            raise GatewayUnavailable(f"Retrieval Gateway không trả lời ({type(exc).__name__})") from exc
        if message.status == "error":
            raise ToolFailed(_said(message, tool))
        return _unwrapped(message.artifact["structured_content"])

    def _open(self) -> _Session:
        with self._starting:           # the first calls may come from agents that run side by side
            if self._session is None:
                try:
                    self._session = _Session(self._connection)
                except Exception as exc:       # noqa: BLE001 - a wrong command, a crash at the start, no answer in time
                    raise GatewayUnavailable(f"không mở được Retrieval Gateway ({type(exc).__name__})") from exc
            return self._session

    def _drop(self, session: _Session) -> None:
        with self._starting:
            if self._session is session:
                self._session = None
        session.close()


class _Session:
    """One server process and its connection, from the first call to the end of the program."""

    def __init__(self, connection: StdioConnection):
        self._loop = asyncio.new_event_loop()
        self._over = asyncio.Event()
        self._ready: Future[Mapping[str, BaseTool]] = Future()
        self._thread = threading.Thread(target=self._loop.run_until_complete, args=(self._live(connection),),
                                        daemon=True)
        self._thread.start()
        self.tools = self._ready.result(seconds_left(START_S))
        atexit.register(self.close)

    async def _live(self, connection: StdioConnection) -> None:
        """Opened and closed in one task, as the MCP library demands."""
        try:
            async with MultiServerMCPClient({SERVER: connection}).session(SERVER) as session:
                self._ready.set_result({t.name: t for t in await load_mcp_tools(session)})
                await self._over.wait()
        except BaseException as exc:   # noqa: BLE001 - also a group of errors; told to whoever waits for the start
            if not self._ready.done():
                self._ready.set_exception(exc)

    def run(self, tool: str, args: dict[str, Any]) -> ToolMessage:
        request = {"type": "tool_call", "id": str(uuid4()), "name": tool, "args": args}
        # In an empty context, or the trace of the question would record the call a second time, with the text of web
        # pages that TracedTools leaves out.
        waiting = Context().run(asyncio.run_coroutine_threadsafe, self.tools[tool].ainvoke(request), self._loop)
        return waiting.result(seconds_left(CALL_S))

    def close(self) -> None:
        if self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._over.set)
            self._thread.join(timeout=5)


def _unwrapped(content: dict[str, Any]) -> Any:
    """MCP wants an object, so a list or a None comes back under the one key "result"."""
    return content["result"] if set(content) == {"result"} else content


def _said(message: ToolMessage, tool: str) -> str:
    text = message.content if isinstance(message.content, str) else " ".join(b.get("text", "") for b in message.content)
    return text.removeprefix(f"{_PREFIX}{tool}: ")
