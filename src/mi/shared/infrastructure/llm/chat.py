"""Ask a chat model: any OpenAI-compatible server (NVIDIA NIM, Ollama) or the Claude API."""
from __future__ import annotations

import json
import urllib.request

from mi.shared.infrastructure.llm.roles import LLMConfigError, RoleSettings


def complete(s: RoleSettings, prompt: str, max_tokens: int = 512, timeout_s: float = 120.0) -> str:
    """One plain chat turn with the model of a role."""
    key = s.api_key
    if not key:
        raise LLMConfigError(f"{s.api_key_env} is empty in .env (needed for role {s.role} on {s.provider})")
    if s.base_url:
        body = json.dumps({"model": s.model, "max_tokens": max_tokens,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(f"{s.base_url}/chat/completions", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.load(resp)
        msg = data["choices"][0]["message"]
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
