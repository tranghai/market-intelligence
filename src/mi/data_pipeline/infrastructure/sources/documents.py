"""Documents saved by hand (legal texts, reports): PDF, .docx, HTML or text.

Used for VN_LEGAL_FTA_TEXTS: the FTAs and the circulars on rules of origin are downloaded
by a person and given to the runner:

  python -m mi ingest --dataset VN_LEGAL_FTA_TEXTS --file "data/docs/fta/TT 11-2020-TT-BCT.pdf" \\
      --source-url "https://vbpl.vn/..."

config: files and source_urls (from --file/--source-url), urls (fetched through the polite
fetcher), titles (file name -> title), doc_type (default legal_text), publisher, sector_codes,
chunk_chars (default 1800), page_texts (registry/page_texts.yaml: the text of pages that are only
scans). The title is the file name without its extension (a web page's own title for HTML), so name
the files the way a citation should read.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mi.data_pipeline.application.ports.sources import HttpClient
from mi.data_pipeline.domain.access import chunk_size
from mi.data_pipeline.domain.chunking import CHUNKER, chunk_document
from mi.data_pipeline.domain.ingestion import FetchContext, ParsedBatch, RawRecord, Release
from mi.data_pipeline.infrastructure.parsing.text import CONTENT_TYPES, extract
from mi.shared.domain.documents import DocumentItem, injection_risk, sha256_of
from mi.shared.domain.legal import doc_number_of


def build_document(payload: bytes, file_name: str, content_type: str, *, canonical_url: str, title: str | None,
                   doc_type: str, publisher: str | None, sector_codes: list[str], max_chars: int,
                   overlap: int, language: str = "vi",
                   page_texts: Sequence[Mapping[str, Any]] = ()) -> DocumentItem:
    ex = extract(payload, file_name, content_type)
    typed = _fill_scanned_pages(ex.pages, page_texts, hashlib.sha256(payload).hexdigest())
    full = "\n".join(ex.pages)
    chunks = chunk_document(ex.pages, ex.tables, max_chars=max_chars, overlap=overlap, has_pages=ex.has_pages)
    name_as_title = re.sub(r"[_\s]+", " ", Path(file_name).stem).strip()
    return DocumentItem(
        canonical_url=canonical_url,
        # A PDF's or Word file's own title is often "Microsoft Word - ..." or a draft name, so the
        # file name wins there; a web page's <title> is usually right.
        title=title or (ex.title if ex.parser == "html" else None) or name_as_title,
        doc_type=doc_type, publisher=publisher, language=language, sector_codes=sector_codes,
        chunks=chunks, text_sha256=sha256_of(full),
        page_count=len(ex.pages) if ex.has_pages else None,
        parser=f"{ex.parser}{typed}+chunk{CHUNKER}", injection_risk=injection_risk(full),
        doc_number=doc_number_of(full, file_name) if doc_type == "legal_text" else None,
    )


def _fill_scanned_pages(pages: list[str], page_texts: Sequence[Mapping[str, Any]], sha256: str) -> str:
    """Puts in the text a person typed for a page of this very file that is only a picture. Returns what to add to the
    name of the parser, so that the version says which pages were typed."""
    filled = []
    for typed in page_texts:
        if typed["sha256"] == sha256 and not pages[typed["page"] - 1].strip():
            pages[typed["page"] - 1] = typed["text"]
            filled.append(str(typed["page"]))
    return f"+typed:{','.join(filled)}" if filled else ""


class LocalDocumentConnector:
    def fetch(self, ctx: FetchContext, http: HttpClient) -> Iterator[RawRecord]:
        cfg = ctx.config
        max_chars, overlap = chunk_size(ctx.retention, ctx.rights.excerpt_max_chars, int(cfg.get("chunk_chars", 1800)))
        meta = {"doc_type": cfg.get("doc_type", "legal_text"), "publisher": cfg.get("publisher"),
                "sector_codes": list(cfg.get("sector_codes") or ["EXPORT"]), "max_chars": max_chars,
                "overlap": overlap, "titles": dict(cfg.get("titles") or {}),
                "page_texts": cfg.get("page_texts") or ()}
        urls_for_files = list(cfg.get("source_urls") or [])
        for i, f in enumerate(cfg.get("files") or []):
            p = Path(f)
            url = urls_for_files[i] if i < len(urls_for_files) and urls_for_files[i] else None
            yield RawRecord(source_url=url or f"file:{p.name}", fetched_at=datetime.now(UTC),
                            content_type=CONTENT_TYPES.get(p.suffix.lower(), "application/octet-stream"),
                            payload=p.read_bytes(), file_name=p.name, release=Release(None, None),
                            meta={**meta, "canonical_url": url or f"file:{p.name}"})
        for u in cfg.get("urls") or []:
            resp = http.get(u)
            headers = {k.lower(): v for k, v in (resp.headers or {}).items()}
            name = u.rstrip("/").rsplit("/", 1)[-1] or "document"
            yield RawRecord(source_url=u, fetched_at=datetime.now(UTC),
                            content_type=headers.get("content-type", ""),
                            payload=resp.body, file_name=name, http_status=resp.status,
                            release=Release(None, None), meta={**meta, "canonical_url": u})

    def parse(self, record: RawRecord) -> ParsedBatch:
        m = record.meta
        try:
            doc = build_document(record.payload, record.file_name, record.content_type,
                                 canonical_url=m["canonical_url"], title=m["titles"].get(record.file_name),
                                 doc_type=m["doc_type"], publisher=m["publisher"], sector_codes=m["sector_codes"],
                                 max_chars=m["max_chars"], overlap=m["overlap"], page_texts=m["page_texts"])
        except Exception as exc:  # noqa: BLE001 - one unreadable file must not stop the others
            return ParsedBatch(skipped=[{"reason": "document_not_read", "file": record.file_name,
                                         "error": f"{type(exc).__name__}: {exc}"[:300]}])
        if not doc.chunks:
            return ParsedBatch(skipped=[{"reason": "no_text", "file": record.file_name,
                                         "note": "a scanned PDF needs OCR first"}])
        return ParsedBatch(documents=[doc])

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        return dict(ctx.cursor or {})
