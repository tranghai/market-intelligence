"""What a dataset's licence allows: how it may be fetched, kept and quoted."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Retention = Literal["full_text", "excerpt_only", "metadata_only"]


@dataclass(frozen=True)
class AccessPolicy:
    """Row of catalog.access_policies."""
    allow_domains: tuple[str, ...]
    respect_robots: bool = True
    min_interval_s: float = 5.0
    user_agent: str = "MI-Research-Bot/0.1"
    daily_quota: int | None = None
    max_bytes: int = 50 * 1024 * 1024


@dataclass(frozen=True)
class Rights:
    """Row of catalog.dataset_rights."""
    may_store_raw: bool
    may_transform: bool
    may_embed: bool
    may_quote: bool
    excerpt_max_chars: int
    cite_only: bool


def text_to_keep(text: str | None, retention: str, excerpt_chars: int) -> str | None:
    """The part of a chunk that may be stored. The database enforces the same limit."""
    if retention == "metadata_only":
        return None
    return text[:excerpt_chars] if text and retention == "excerpt_only" else text


def quote_to_keep(kept_text: str | None, may_quote: bool, excerpt_chars: int) -> str | None:
    """The quote stored as evidence for a chunk."""
    return kept_text[:excerpt_chars] if kept_text and may_quote else None


def chunk_size(retention: str, excerpt_chars: int, configured: int) -> tuple[int, int]:
    """(max_chars, overlap) that the dataset's retention allows."""
    if retention == "excerpt_only":
        return excerpt_chars, 0
    return configured, min(200, configured // 8)
