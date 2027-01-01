"""Traces in LangSmith: every step, model call and token count of a question. Private text is covered, and the text of
web pages is left out, because it may not be stored."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.tools import StructuredTool
from langchain_core.tracers import LangChainTracer
from langsmith import Client
from langsmith.anonymizer import create_anonymizer

from mi.harness.application.ports import GatewayTools

_WEB_TOOLS = {"search_web", "read_web_page"}
FLUSH_S = 15                          # without a connection the answer must not wait for its trace

cover_private_text = create_anonymizer([
    {"pattern": r"(?s)<web_pages>.*?</web_pages>", "replace": "[trích đoạn web, không lưu]"},
    {"pattern": r"\b(?:nvapi-|sk-|tvly-|lsv2_)[\w-]{8,}", "replace": "[khóa]"},
    {"pattern": r"(?i)\bpassword\s*=\s*\S+", "replace": "password=[ẩn]"},
    {"pattern": r"(?i)\buser(?:=| \")[\w.-]+\"?", "replace": "user=[ẩn]"},
    {"pattern": r"[\w.+-]+@[\w-]+\.[\w.]+", "replace": "[email]"},
    {"pattern": r"(?<!\d)(?:\+84|0)\d{9}(?!\d)", "replace": "[số điện thoại]"},
])


@contextmanager
def langsmith_trace(api_key: str | None, project: str) -> Iterator[list[BaseCallbackHandler]]:
    """Callbacks that send the trace; none without a key. Waits at the end for the trace to be sent."""
    if not api_key:
        yield []
        return
    client = Client(api_key=api_key, anonymizer=cover_private_text)
    try:
        yield [LangChainTracer(project_name=project, client=client)]
    finally:
        client.flush(FLUSH_S)


class TracedTools:
    """The gateway, with each call shown as a tool in the trace of the step that makes it."""

    def __init__(self, gateway: GatewayTools):
        self._gateway = gateway

    def call(self, tool: str, **args: Any) -> Any:
        found: list[Any] = []

        def run(**given: Any) -> Any:
            found.append(self._gateway.call(tool, **given))
            return [{"title": p["title"], "url": p["url"]} for p in found[0]] if tool in _WEB_TOOLS else found[0]
        traced = StructuredTool.from_function(run, name=tool, description="Retrieval Gateway", infer_schema=False,
                                              args_schema={"type": "object", "properties": {}})
        traced.invoke(args)
        return found[0]
