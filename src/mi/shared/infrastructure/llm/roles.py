"""Which model plays which role, from the settings in .env:

    MI_LLM_PROVIDER=nim            # for every role: nim (NVIDIA, default), openai, ollama (local) or anthropic
    MI_WORKER_PROVIDER=ollama      # optional: one role on another provider
    NIM_AGENT_MODEL=...            # the model each provider uses for each role

Roles: agent (lead agent and brief writer), worker (sub-agents that read and extract), judge (RAGAS judge; keep it
fixed across eval runs so scores stay comparable). A provider that fails is reported, never swapped for another
one: a silent switch would change the model behind a brief or an eval run."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

ROLES = ("agent", "worker", "judge")
PROVIDERS = ("nim", "openai", "ollama", "anthropic")

# Used only when .env leaves a model empty. Change them in .env, not here.
DEFAULT_MODELS = {
    "nim": {
        "agent": "qwen/qwen4-35b-a3b",
        "worker": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "judge": "thinkingmachines/inkling-2-small",
    },
    "openai": {"agent": "gpt-6.1-sol", "worker": "gpt-6-luna", "judge": "gpt-6.1-sol"},
    # One small model for the three roles: it has to share an 8 GB card with its context.
    "ollama": {"agent": "qwen3.5:4b", "worker": "qwen3.5:4b", "judge": "qwen3.5:4b"},
    "anthropic": {
        "agent": "claude-opus-5-5",
        "worker": "claude-sonnet-5-5",
        "judge": "claude-opus-5-5",
    },
}
API_KEY_ENV = {"nim": "NVIDIA_API_KEY", "openai": "OPENAI_API_KEY", "ollama": None, "anthropic": "ANTHROPIC_API_KEY"}
# Servers that speak the OpenAI chat API; <PROVIDER>_BASE_URL in .env replaces an address.
BASE_URLS = {
    "nim": "https://integrate.api.nvidia.com/v1",
    "openai": "https://api.openai.com/v1",
    "ollama": "http://localhost:11434/v1",
}


class LLMConfigError(ValueError):
    """A setting in .env is missing or not one of the allowed values."""


@dataclass(frozen=True)
class RoleSettings:
    role: str
    provider: str
    model: str
    api_key_env: str | None  # None: the provider needs no key (Ollama)
    base_url: str | None  # OpenAI-compatible providers; the Claude SDK knows its own endpoint
    api_key: str | None = field(default=None, repr=False)  # None when it is missing


def _value(env: Mapping[str, str], name: str) -> str:
    return (env.get(name) or "").strip()


def settings_for(role: str, env: Mapping[str, str]) -> RoleSettings:
    """Provider and model for one role, from MI_<ROLE>_PROVIDER or MI_LLM_PROVIDER."""
    if role not in ROLES:
        raise LLMConfigError(f"unknown role {role!r}; use one of {', '.join(ROLES)}")
    provider = (_value(env, f"MI_{role.upper()}_PROVIDER") or _value(env, "MI_LLM_PROVIDER") or "nim").lower()
    if provider not in PROVIDERS:
        raise LLMConfigError(f"provider {provider!r} for role {role}; use one of {', '.join(PROVIDERS)}")
    model = _value(env, f"{provider.upper()}_{role.upper()}_MODEL") or DEFAULT_MODELS[provider][role]
    base_url = None
    if provider in BASE_URLS:
        base_url = (_value(env, f"{provider.upper()}_BASE_URL") or BASE_URLS[provider]).rstrip("/")
    key_name = API_KEY_ENV[provider]
    # Ollama ignores the key, but OpenAI clients want one.
    return RoleSettings(role, provider, model, key_name, base_url,
                        api_key="ollama" if key_name is None else env.get(key_name) or None)


def all_settings(env: Mapping[str, str]) -> list[RoleSettings]:
    return [settings_for(r, env) for r in ROLES]
