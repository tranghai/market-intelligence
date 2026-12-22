"""Documents saved by hand (legal texts, reports): PDF, .docx, HTML or text. Draft by Claude, 2026-12-21.

Used for VN_LEGAL_FTA_TEXTS: the FTAs and the circulars on rules of origin are downloaded
by a person and given to the runner:

  python -m mi.ingest.run --dataset VN_LEGAL_FTA_TEXTS --file "data/docs/fta/TT 11-2020-TT-BCT.pdf" \\
      --source-url "https://vbpl.vn/..."

config: files and source_urls (from --file/--source-url), urls (fetched through the polite
fetcher), titles (file name -> title), doc_type (default legal_text), publisher, sector_codes,
chunk_chars (default 1800). The title is the file name without its extension (a web page's
own title for HTML), so name the files the way a citation should read.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from mi.connectors.contract import ChunkPiece, DocumentItem, FetchContext, ParsedBatch, RawRecord, Release
from mi.docs.chunk import CHUNKER, chunk_document
from mi.docs.extract import extract, injection_risk

CONTENT_TYPES = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 ".html": "text/html", ".htm": "text/html", ".txt": "text/plain", ".md": "text/markdown"}


def chunk_size(retention: str, excerpt_chars: int, configured: int) -> tuple[int, int]:
    """(max_chars, overlap) that the dataset's retention allows."""
    if retention == "excerpt_only":
        return excerpt_chars, 0
    return configured, min(200, configured // 8)


_NUM_IN_TEXT = re.compile(r"S[ốỐ]\s*(?:hiệu)?\s*:?\s*(\d{1,4})\s*/\s*(\d{4})\s*/\s*([A-ZĐ]{2,}(?:\s*-\s*[A-ZĐ]{2,})+)")
_NUM_IN_NAME = re.compile(r"(?<!\d)(\d{1,4})[-_.](\d{4})[-_.]?((?:TT|NĐ|ND|QĐ|QD|TTLT)[-_][A-ZĐ]{2,}(?:[-_][A-ZĐ]{2,})*)",
                          re.IGNORECASE)


def doc_number_of(text: str, file_name: str) -> str | None:
    """The legal text's number, e.g. 14/2026/TT-BCT: from "Số: 14/2026/TT-BCT" near the top of
    the text, else from a file name like EVFTA_14-2026_TT-BCT.pdf."""
    m = _NUM_IN_TEXT.search(text[:4000])
    if m:
        return f"{int(m.group(1)):02d}/{m.group(2)}/{re.sub(r'\s+', '', m.group(3))}"
    m = _NUM_IN_NAME.search(Path(file_name).stem)
    if m:
        return f"{int(m.group(1)):02d}/{m.group(2)}/{m.group(3).upper().replace('_', '-')}"
    return None


def build_document(payload: bytes, file_name: str, content_type: str, *, canonical_url: str, title: str | None,
                   doc_type: str, publisher: str | None, sector_codes: list[str], max_chars: int,
                   overlap: int, language: str = "vi") -> DocumentItem:
    ex = extract(payload, file_name, content_type)
    full = "\n".join(ex.pages)
    chunks = chunk_document(ex.pages, ex.tables, max_chars=max_chars, overlap=overlap, has_pages=ex.has_pages)
    return DocumentItem(
        canonical_url=canonical_url,
        # A PDF's or Word file's own title is often "Microsoft Word - ..." or a draft name, so the
        # file name wins there; a web page's <title> is usually right.
        title=title or (ex.title if ex.parser == "html" else None) or re.sub(r"[_\s]+", " ", Path(file_name).stem).strip(),
        doc_type=doc_type, publisher=publisher, language=language, sector_codes=sector_codes,
        chunks=[ChunkPiece(c.text, c.page_from, c.page_to, c.section_path, c.char_start, c.char_end) for c in chunks],
        text_sha256=hashlib.sha256(full.encode("utf-8")).hexdigest(),
        page_count=len(ex.pages) if ex.has_pages else None, parser=f"{ex.parser}+chunk{CHUNKER}", injection_risk=injection_risk(full),
        doc_number=doc_number_of(full, file_name) if doc_type == "legal_text" else None,
    )


class LocalDocumentConnector:
    source_code = "VN_LEGAL_DB"

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        return ([{"file": f} for f in ctx.config.get("files") or []]
                + [{"url": u} for u in ctx.config.get("urls") or []])

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        cfg = ctx.config
        max_chars, overlap = chunk_size(ctx.retention, ctx.rights.excerpt_max_chars, int(cfg.get("chunk_chars", 1800)))
        meta = {"doc_type": cfg.get("doc_type", "legal_text"), "publisher": cfg.get("publisher"),
                "sector_codes": list(cfg.get("sector_codes") or ["EXPORT"]), "max_chars": max_chars,
                "overlap": overlap, "titles": dict(cfg.get("titles") or {})}
        urls_for_files = list(cfg.get("source_urls") or [])
        for i, f in enumerate(cfg.get("files") or []):
            p = Path(f)
            url = urls_for_files[i] if i < len(urls_for_files) and urls_for_files[i] else None
            yield RawRecord(source_url=url or f"file:{p.name}", fetched_at=datetime.now(timezone.utc),
                            content_type=CONTENT_TYPES.get(p.suffix.lower(), "application/octet-stream"),
                            payload=p.read_bytes(), file_name=p.name, release=Release(None, None),
                            meta={**meta, "canonical_url": url or f"file:{p.name}"})
        for u in cfg.get("urls") or []:
            resp = http.get(u)
            name = u.rstrip("/").rsplit("/", 1)[-1] or "document"
            yield RawRecord(source_url=u, fetched_at=datetime.now(timezone.utc),
                            content_type={k.lower(): v for k, v in (resp.headers or {}).items()}.get("content-type", ""),
                            payload=resp.body, file_name=name, http_status=resp.status,
                            release=Release(None, None), meta={**meta, "canonical_url": u})

    def parse(self, record: RawRecord) -> ParsedBatch:
        m = record.meta
        try:
            doc = build_document(record.payload, record.file_name, record.content_type,
                                 canonical_url=m["canonical_url"], title=m["titles"].get(record.file_name),
                                 doc_type=m["doc_type"], publisher=m["publisher"], sector_codes=m["sector_codes"],
                                 max_chars=m["max_chars"], overlap=m["overlap"])
        except Exception as exc:          # one unreadable file must not stop the others
            return ParsedBatch(skipped=[{"reason": "document_not_read", "file": record.file_name,
                                         "error": f"{type(exc).__name__}: {exc}"[:300]}])
        if not doc.chunks:
            return ParsedBatch(skipped=[{"reason": "no_text", "file": record.file_name,
                                         "note": "a scanned PDF needs OCR first"}])
        return ParsedBatch(documents=[doc])

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        return dict(ctx.cursor or {})
