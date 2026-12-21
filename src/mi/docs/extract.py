"""Text out of PDF, Word (.docx), HTML and plain text files. Draft by Claude, 2026-12-21.

Each extractor returns pages of text (one page for formats without pages) and the tables it
found, each table as rows of cells with its first row as the header. Nothing here runs code
from the file: .docx is read as XML from the zip, HTML is reduced to text with the standard
library, and PDF goes through pdfplumber.
"""
from __future__ import annotations

import html
import io
import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any


@dataclass
class Extracted:
    pages: list[str]
    tables: list[tuple[int | None, list[list[str]]]] = field(default_factory=list)   # (page, rows)
    title: str | None = None
    parser: str = ""
    has_pages: bool = True


def _clean(s: str | None) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", (s or "")).strip()


def extract_pdf(payload: bytes) -> Extracted:
    import pdfplumber

    pages: list[str] = []
    tables: list[tuple[int | None, list[list[str]]]] = []
    with pdfplumber.open(io.BytesIO(payload)) as pdf:
        title = _clean((pdf.metadata or {}).get("Title")) or None
        for no, page in enumerate(pdf.pages, start=1):
            pages.append(page.extract_text() or "")
            for t in page.extract_tables() or []:
                rows = [[_clean(c) for c in row] for row in t if row and any(c for c in row)]
                if len(rows) >= 2:
                    tables.append((no, rows))
    return Extracted(pages, tables, title, parser=f"pdfplumber@{pdfplumber.__version__}")


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_docx(payload: bytes) -> Extracted:
    from xml.etree import ElementTree as ET

    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        title = None
        if "docProps/core.xml" in z.namelist():
            core = ET.fromstring(z.read("docProps/core.xml"))
            t = core.find("{http://purl.org/dc/elements/1.1/}title")
            title = _clean(t.text) if t is not None and t.text else None
    body = root.find(f"{_W}body")
    lines: list[str] = []
    tables: list[tuple[int | None, list[list[str]]]] = []

    def text_of(el: Any) -> str:
        return _clean("".join(t.text or "" for t in el.iter(f"{_W}t")))

    for el in list(body) if body is not None else []:
        if el.tag == f"{_W}p":
            lines.append(text_of(el))
        elif el.tag == f"{_W}tbl":
            rows = [[text_of(tc) for tc in tr.findall(f"{_W}tc")] for tr in el.findall(f"{_W}tr")]
            rows = [r for r in rows if any(r)]
            if len(rows) >= 2:
                tables.append((None, rows))
            lines.extend(" | ".join(r) for r in rows)
    return Extracted(["\n".join(lines)], tables, title, parser="docx-xml", has_pages=False)


class _HtmlText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "form"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)
        elif not self.skip:
            self.out.append(data)


def extract_html(payload: bytes) -> Extracted:
    p = _HtmlText()
    p.feed(payload.decode("utf-8", "replace"))
    text = "\n".join(_clean(line) for line in "".join(p.out).splitlines())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return Extracted([text], [], _clean(html.unescape("".join(p.title))) or None, parser="html", has_pages=False)


def extract_plain(payload: bytes) -> Extracted:
    return Extracted([payload.decode("utf-8-sig", "replace")], [], None, parser="text", has_pages=False)


def extract(payload: bytes, file_name: str, content_type: str = "") -> Extracted:
    name = file_name.lower()
    if name.endswith(".pdf") or "pdf" in content_type or payload[:5] == b"%PDF-":
        return extract_pdf(payload)
    if name.endswith(".docx") or payload[:2] == b"PK":
        return extract_docx(payload)
    if name.endswith((".html", ".htm")) or "html" in content_type:
        return extract_html(payload)
    if name.endswith((".txt", ".md")) or content_type.startswith("text/"):
        return extract_plain(payload)
    raise ValueError(f"unsupported file type: {file_name} (PDF, .docx, HTML and text are read; save .doc as .docx)")


# Text that tries to instruct a model reading it. A document that has it is kept, but marked so
# retrieval leaves it out by default (doc.document_versions.injection_risk).
_INJECTION = re.compile(
    r"(ignore (all |any )?(previous|prior|above) instructions|disregard (the )?(system|previous) prompt|"
    r"you are now (a|an) |bỏ qua (mọi|tất cả|các) (hướng dẫn|chỉ dẫn)|system prompt)", re.I)


def injection_risk(text: str) -> str:
    return "high" if _INJECTION.search(text) else "none"
