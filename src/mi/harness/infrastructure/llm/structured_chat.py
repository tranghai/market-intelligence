"""Replies in a given form from any server with the OpenAI chat API (NVIDIA NIM, OpenAI, Ollama), through LangChain."""
from __future__ import annotations

from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from openai import OpenAIError
from pydantic import BaseModel, ValidationError

from mi.harness.application.ports import ModelUnavailable
from mi.harness.infrastructure.time_limit import seconds_left
from mi.shared.infrastructure.llm.roles import LLMConfigError, RoleSettings

TIMEOUT_S = 90
MAX_TOKENS = 4096                     # reasoning counts too


def chat_model(s: RoleSettings, *, think: bool) -> ChatOpenAI:
    """think: whether a NIM model reasons before it answers; other providers keep their own default."""
    if not s.base_url:
        raise LLMConfigError(f"provider {s.provider} is not connected to the agent yet; use nim, openai or ollama")
    if not s.api_key:
        raise LLMConfigError(f"{s.api_key_env} is empty in .env (needed for role {s.role} on {s.provider})")
    # OpenAI wants the new name of the limit, which LangChain sends; the other servers may only know the old one.
    # Its reasoning models also refuse a temperature; the others get 0, so that a question is read the same way twice.
    own: dict[str, Any] = ({"max_completion_tokens": MAX_TOKENS} if s.provider == "openai"
                           else {"temperature": 0, "extra_body": {"max_tokens": MAX_TOKENS}})
    if s.provider == "nim":
        own["extra_body"]["chat_template_kwargs"] = {"enable_thinking": think}
    return ChatOpenAI(model=s.model, api_key=s.api_key, base_url=s.base_url, timeout=TIMEOUT_S, max_retries=1, **own)


def ask[Reply: BaseModel](chat: ChatOpenAI, schema: type[Reply], instructions: str, content: str) -> Reply:
    """A reply in the form of schema. A reply in another form is asked for once more, with the error."""
    messages = [("system", instructions), ("user", content)]
    structured = chat.with_structured_output(schema, method="json_schema", strict=True)
    for _ in range(2):
        try:
            if (reply := structured.invoke(messages, timeout=seconds_left(TIMEOUT_S))) is not None:
                return reply
        except (ValidationError, OutputParserException) as exc:
            messages = [*messages, ("user", f"Câu trả lời trước sai mẫu JSON: {str(exc)[:500]}")]
        except OpenAIError as exc:
            raise ModelUnavailable(f"model {chat.model_name} không trả lời ({type(exc).__name__})") from exc
    raise ModelUnavailable(f"model {chat.model_name} trả lời sai mẫu hai lần")


def tag(name: str, text: str) -> str:
    """The text between tags it cannot close itself."""
    return f"<{name}>\n{text.replace('<', '‹').replace('>', '›')}\n</{name}>"
