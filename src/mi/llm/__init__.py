"""Model settings for the agents and the eval judge, read from the environment (.env).

Draft by Claude, 2026-12-20. Louis switches provider or model by editing .env only:

    MI_LLM_PROVIDER=nim            # nim (NVIDIA NIM) or anthropic (Claude API), for every role
    MI_JUDGE_PROVIDER=anthropic    # optional: one role on another provider
    NIM_AGENT_MODEL=...            # the model each provider uses for each role

Roles: agent (lead agent and brief writer), worker (sub-agents that read and extract),
judge (RAGAS judge; keep it fixed across eval runs so scores stay comparable).
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass

ROLES = ("agent", "worker", "judge")
PROVIDERS = ("nim", "anthropic")

# Used only when .env leaves a model empty. Change them in .env, not here.
DEFAULT_MODELS = {
    "nim": {
        "agent": "qwen/qwen4-35b-a3b",
        "worker": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "judge": "thinkingmachines/inkling-2-small",
    },
    "anthropic": {
        "agent": "claude-opus-5-5",
        "worker": "claude-sonnet-5-5",
        "judge": "claude-opus-5-5",
    },
}
API_KEY_ENV = {"nim": "NVIDIA_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
DEFAULT_NIM_BASE_URL = "https://integrate.api.nvidia.com/v1"


class LLMConfigError(ValueError):
    """A setting in .env is missing or not one of the allowed values."""


@dataclass(frozen=True)
class RoleSettings:
    role: str
    provider: str
    model: str
    api_key_env: str
    base_url: str | None  # NIM only; the Claude SDK knows its own endpoint

    @property
    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) or None


def _env(name: str, env: dict[str, str]) -> str:
    return (env.get(name) or "").strip()


def settings_for(role: str, env: dict[str, str] | None = None) -> RoleSettings:
    """Provider and model for one role, from MI_<ROLE>_PROVIDER or MI_LLM_PROVIDER."""
    env = dict(os.environ) if env is None else env
    if role not in ROLES:
        raise LLMConfigError(f"unknown role {role!r}; use one of {', '.join(ROLES)}")
    provider = (_env(f"MI_{role.upper()}_PROVIDER", env) or _env("MI_LLM_PROVIDER", env) or "nim").lower()
    if provider not in PROVIDERS:
        raise LLMConfigError(f"provider {provider!r} for role {role}; use one of {', '.join(PROVIDERS)}")
    model = _env(f"{provider.upper()}_{role.upper()}_MODEL", env) or DEFAULT_MODELS[provider][role]
    base_url = (_env("NIM_BASE_URL", env) or DEFAULT_NIM_BASE_URL).rstrip("/") if provider == "nim" else None
    return RoleSettings(role, provider, model, API_KEY_ENV[provider], base_url)


def all_settings(env: dict[str, str] | None = None) -> list[RoleSettings]:
    return [settings_for(r, env) for r in ROLES]


def complete(role: str, prompt: str, max_tokens: int = 512, timeout_s: float = 120.0) -> str:
    """One plain chat turn for a role. Enough for checks; agents can build richer calls on settings_for()."""
    s = settings_for(role)
    key = s.api_key
    if not key:
        raise LLMConfigError(f"{s.api_key_env} is empty in .env (needed for role {role} on {s.provider})")
    if s.provider == "nim":
        body = json.dumps({"model": s.model, "max_tokens": max_tokens,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(f"{s.base_url}/chat/completions", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.load(resp)
        msg = data["choices"][0]["message"]
        return msg.get("content") or msg.get("reasoning_content") or ""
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
