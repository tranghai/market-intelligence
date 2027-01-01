"""The settings in .env. This is the only module that reads environment variables."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
REGISTRY_DIR = REPO_ROOT / "registry"
PAGE_TEXTS_FILE = REGISTRY_DIR / "page_texts.yaml"
AGENTS_DIR = REPO_ROOT / "config" / "agents"
MODELS_FILE = REPO_ROOT / "config" / "models.yaml"
GOLDEN_DIR = REPO_ROOT / "evals" / "golden"
COSTS_FILE = REPO_ROOT / "evals" / "costs.yaml"
LOGS_DIR = REPO_ROOT / "logs"
BRIEFS_DIR = REPO_ROOT / "data" / "briefs"


def load_dotenv(path: str | Path = ".env") -> None:
    """Plain KEY=VALUE lines into the environment. Values already set win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class RawStoreSettings:
    """MI_RAW_STORE=minio (default) or local."""
    kind: str
    bucket: str
    local_dir: str
    endpoint: str
    access_key: str | None = field(default=None, repr=False)
    secret_key: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> RawStoreSettings:
        return cls(kind=(env.get("MI_RAW_STORE") or "minio").lower(), bucket=f"{env.get('MI_BUCKET_PREFIX', 'mi')}-raw",
                   local_dir=env.get("MI_LOCAL_RAW_DIR") or "data/raw_store",
                   endpoint=env.get("MI_MINIO_ENDPOINT") or f"localhost:{env.get('MINIO_API_PORT', '9000')}",
                   access_key=env.get("MINIO_ROOT_USER"), secret_key=env.get("MINIO_ROOT_PASSWORD"))


@dataclass(frozen=True)
class Settings:
    ingest_dsn: str = field(repr=False)
    gateway_dsn: str | None = field(repr=False)
    tenant_id: str
    user_id: str                      # whose runs the chat keeps
    gateway_max_calls: int
    gateway_over_mcp: bool            # agents reach the gateway as a server of its own
    qdrant_url: str
    qdrant_collection: str
    embedder: str                     # bge-m3, or hash for tests
    embed_model_path: str | None
    reranker: str                     # none, or bge for a second reading of the best passages
    embed_max_tokens: int
    raw_store: RawStoreSettings
    langsmith_key: str | None = field(repr=False)
    langsmith_project: str
    env: Mapping[str, str] = field(repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        return cls(
            ingest_dsn=env.get("MI_INGEST_DSN") or f"dbname={env.get('MI_DB', 'mi')}",
            gateway_dsn=env.get("MI_GATEWAY_DSN") or None, tenant_id=env.get("MI_TENANT_ID", ""),
            user_id=env.get("MI_USER_ID", ""),
            gateway_max_calls=int(env.get("MI_GATEWAY_MAX_CALLS", "200")),
            gateway_over_mcp=env.get("MI_GATEWAY", "direct").lower() == "mcp",
            qdrant_url=env.get("MI_QDRANT_URL", "http://localhost:6333"),
            qdrant_collection=env.get("MI_QDRANT_COLLECTION", "mi_chunks"),
            embedder=env.get("MI_EMBEDDER", "bge-m3"), embed_model_path=env.get("MI_EMBED_MODEL_PATH") or None,
            embed_max_tokens=int(env.get("MI_EMBED_MAX_TOKENS", "1024")),
            reranker=env.get("MI_RERANKER", "none").lower(), raw_store=RawStoreSettings.from_env(env),
            langsmith_key=(env.get("LANGSMITH_API_KEY") or "").strip() or None,
            langsmith_project=env.get("LANGSMITH_PROJECT") or "market-intelligence", env=env)

    @classmethod
    def load(cls, dotenv: str | Path = ".env") -> Settings:
        load_dotenv(dotenv)
        os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")      # RAGAS reports its use to its makers otherwise
        return cls.from_env(os.environ)

    def secret(self, ref: str) -> str | None:
        """The value behind a reference such as env:COMTRADE_API_KEY."""
        return (self.env.get(ref.removeprefix("env:")) or "").strip() or None
