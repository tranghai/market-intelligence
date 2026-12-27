"""Ask a chat model: any OpenAI-compatible server (NVIDIA NIM, OpenAI, Ollama) or the Claude API."""
from __future__ import annotations

import json
import urllib.request
from typing import Any

from mi.shared.infrastructure.llm.roles import LLMConfigError, RoleSettings


def chat_message(s: RoleSettings, prompt: str, max_tokens: int, timeout_s: float, **options: Any) -> dict[str, Any]:
    """The reply of an OpenAI-compatible server, with its tool calls. options go into the request as they are."""
    # OpenAI's reasoning models refuse max_tokens; the other servers may not know the new name.
    limit = "max_completion_tokens" if s.provider == "openai" else "max_tokens"
    body = json.dumps({"model": s.model, limit: max_tokens, "messages": [{"role": "user", "content": prompt}],
                       **options}).encode()
    req = urllib.request.Request(f"{s.base_url}/chat/completions", data=body, method="POST",
                                 headers={"Authorization": f"Bearer {s.api_key}",
                                          "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.load(resp)["choices"][0]["message"]


def complete(s: RoleSettings, prompt: str, max_tokens: int = 512, timeout_s: float = 120.0) -> str:
    """One plain chat turn with the model of a role."""
    key = s.api_key
    if not key:
        raise LLMConfigError(f"{s.api_key_env} is empty in .env (needed for role {s.role} on {s.provider})")
    if s.base_url:
        msg = chat_message(s, prompt, max_tokens, timeout_s)
        return msg.get("content") or msg.get("reasoning_content") or msg.get("reasoning") or ""
    try:
        import anthropic  # optional: pip install anthropic
    except ImportError as exc:
        raise LLMConfigError("provider anthropic needs the anthropic package: pip install anthropic") from exc
    client = anthropic.Anthropic(api_key=key)
    msg = client.messages.create(model=s.model, max_tokens=max_tokens,
                                 messages=[{"role": "user", "content": prompt}])
    if msg.stop_reason == "refusal":
        return "(refused)"
    return "".join(b.text for b in msg.content if b.type == "text")
