"""Documents and their chunks."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ChunkPiece:
    """One chunk of a document, as doc.document_chunks stores it."""
    text: str | None
    page_from: int | None = None
    page_to: int | None = None
    section_path: list[str] = field(default_factory=list)
    char_start: int | None = None
    char_end: int | None = None


@dataclass
class DocumentItem:
    """A document for doc.documents and its current version. A new text_sha256 makes a new version."""
    canonical_url: str
    title: str | None
    doc_type: str                       # legal_text, news, stat_report ... (doc.documents CHECK)
    chunks: list[ChunkPiece]
    text_sha256: str
    publisher: str | None = None
    language: str = "vi"
    published_at: datetime | None = None
    sector_codes: list[str] = field(default_factory=list)
    page_count: int | None = None
    parser: str | None = None           # e.g. "docx-xml+chunk2"
    injection_risk: str = "none"        # none, low, high
    doc_number: str | None = None       # legal texts: 14/2026/TT-BCT, ties to doc.legal_register


@dataclass
class DocumentLoadResult:
    new_documents: int = 0
    new_versions: int = 0
    unchanged: int = 0
    chunks: int = 0


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_file_address(url: str | None) -> bool:
    """A document saved by hand whose web address is not known: "file:name.pdf"."""
    return (url or "").startswith("file:")


def chunker_version(parser: str | None) -> str:
    m = re.search(r"\+chunk(\d+)$", parser or "")
    return m.group(1) if m else ""


def same_version(old_sha256: str, old_parser: str | None, doc: DocumentItem) -> bool:
    """The same text split by the same chunker adds nothing."""
    return old_sha256 == doc.text_sha256 and chunker_version(old_parser) == chunker_version(doc.parser)


def embedding_text(title: str | None, section_path: list[str] | None, text: str) -> str:
    """What the embedding model sees: title and section give a short chunk its context."""
    head = " > ".join([t for t in [title] + list(section_path or []) if t])
    return f"{head}\n{text}" if head else text


# Text that tries to instruct a model reading it. A document that has it is kept, but marked so
# retrieval leaves it out (doc.document_versions.injection_risk).
_INJECTION = re.compile(
    r"(ignore (all |any )?(previous|prior|above) instructions|disregard (the )?(system|previous) prompt|"
    r"you are now (a|an) |bỏ qua (mọi|tất cả|các) (hướng dẫn|chỉ dẫn)|system prompt)", re.I)


def injection_risk(text: str) -> str:
    return "high" if _INJECTION.search(text) else "none"
