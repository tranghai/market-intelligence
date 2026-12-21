"""Split document text into chunks for retrieval. Draft by Claude, 2026-12-21.

Text: paragraphs are packed into chunks of up to max_chars, and a new chunk starts at a
legal heading ("Chương", "Mục", "Điều", "Phụ lục", "Chapter", "Section", "Article", "Annex")
once the current one has some text, so an article is rarely split from its heading. Each
chunk keeps its pages, its place in the document (section path) and its character span
in the page-joined text, which is what a citation points to.

Tables: rows are packed the same way, and every chunk of a table starts with the table's
header row, so a row is never read without its column names.

For excerpt-only datasets max_chars is the excerpt limit and there is no overlap.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# (level, pattern). Level 0 resets everything below it.
HEADINGS = [
    (0, re.compile(r"^(CHƯƠNG|Chương|CHAPTER|Chapter|PHỤ LỤC|Phụ lục|ANNEX|Annex|PHẦN|Phần|PART|Part)\s+[\dIVXLCDM]+[A-Z]?\b")),
    (1, re.compile(r"^(MỤC|Mục|SECTION|Section)\s+[\dIVXLCDM]+[A-Z]?\b")),
    (2, re.compile(r"^(Điều|ĐIỀU|Article|ARTICLE)\s+\d+[a-z]?(\.\d+)?\b")),
]


@dataclass
class Chunk:
    text: str
    page_from: int | None
    page_to: int | None
    section_path: list[str] = field(default_factory=list)
    char_start: int = 0
    char_end: int = 0
    kind: str = "text"            # text | table


def heading_level(line: str) -> int | None:
    for level, pat in HEADINGS:
        if pat.match(line):
            return level
    return None


def _paragraphs(pages: list[str], has_pages: bool) -> list[tuple[str, int | None, int, int]]:
    """(paragraph, page, start, end) with start and end in the page-joined text. Lines are joined back into paragraphs
    unless a line is a heading, ends a sentence, or the next one starts a list item."""
    out: list[tuple[str, int | None, int, int]] = []
    offset = 0
    for pno, page in enumerate(pages, start=1):
        page_no = pno if has_pages else None
        buf: list[str] = []
        start = end = offset
        pos = offset
        for raw in page.split("\n"):
            line = raw.strip()
            line_pos = pos + (len(raw) - len(raw.lstrip()))
            line_end = line_pos + len(line)
            pos += len(raw) + 1
            if not line:
                if buf:
                    out.append((" ".join(buf), page_no, start, end))
                    buf = []
                continue
            level = heading_level(line)
            if level is not None or re.match(r"^([a-zđ]\)|\d+[\.\)]|[-•–])\s", line):
                if buf:
                    out.append((" ".join(buf), page_no, start, end))
                buf, start, end = [line], line_pos, line_end
                if level is not None and len(line) < 200:
                    out.append((line, page_no, line_pos, line_end))
                    buf = []
                continue
            if not buf:
                start = line_pos
            buf.append(line)
            end = line_end
            if re.search(r"[.:;!?]$", line) and len(" ".join(buf)) > 200:
                out.append((" ".join(buf), page_no, start, end))
                buf = []
        if buf:
            out.append((" ".join(buf), page_no, start, end))
        offset += len(page) + 1          # pages are joined with "\n"
    return out


def chunk_text(pages: list[str], *, max_chars: int = 1800, overlap: int = 200, min_chars: int = 300,
               has_pages: bool = True) -> list[Chunk]:
    chunks: list[Chunk] = []
    path: list[str | None] = [None, None, None]
    cur: list[tuple[str, int | None, int, int]] = []
    carried = False                       # cur holds only the overlap from the chunk before
    cur_path: list[str] = []

    def size() -> int:
        return sum(len(p) + 1 for p, *_ in cur)

    def flush(keep_overlap: bool = True) -> None:
        nonlocal cur, carried
        if cur and not carried:
            pages_ = [pg for _, pg, _, _ in cur if pg is not None]
            chunks.append(Chunk("\n".join(p for p, *_ in cur).strip(), min(pages_) if pages_ else None,
                                max(pages_) if pages_ else None, list(cur_path), cur[0][2], cur[-1][3]))
        tail = cur[-1] if cur else None
        if keep_overlap and tail and overlap and len(tail[0]) <= overlap and heading_level(tail[0]) is None:
            cur, carried = [tail], True
        else:
            cur, carried = [], False

    def add(item: tuple[str, int | None, int, int]) -> None:
        nonlocal cur_path, carried
        if not cur or carried and len(cur) == 1:
            cur_path = [p for p in path if p]
        cur.append(item)
        carried = False

    for para, page, start, end in _paragraphs(pages, has_pages):
        level = heading_level(para)
        if level is not None:
            if carried or (cur and size() >= min_chars):
                flush(keep_overlap=False)   # no overlap across a heading
            path[level] = para[:120]
            for lower in range(level + 1, len(path)):
                path[lower] = None
            if cur:                         # a short chunk takes the place of its newest heading
                cur_path = [p for p in path if p]
        while len(para) > max_chars - (size() if cur else 0):   # too long: fill this chunk, cut at a space
            room = max_chars - (size() if cur else 0)
            if room < max_chars // 3:
                flush()
                room = max_chars
                if len(para) <= room:
                    break
            cut = para.rfind(" ", 0, room)
            cut = cut if cut > room // 2 else room
            add((para[:cut], page, start, start + cut))
            flush()
            rest = para[cut:]
            para, start = rest.lstrip(), start + cut + len(rest) - len(rest.lstrip())
        if not para:
            continue
        if cur and size() + len(para) > max_chars:
            flush()
        add((para, page, start, end))
    flush(keep_overlap=False)
    return [c for c in chunks if c.text]


def chunk_table(rows: list[list[str]], page: int | None, *, max_chars: int = 1800,
                caption: str | None = None) -> list[Chunk]:
    header = " | ".join(rows[0])
    label = caption or (f"Bảng trang {page}" if page else "Bảng")
    chunks: list[Chunk] = []
    body: list[str] = []
    for row in rows[1:]:
        line = " | ".join(row)
        if body and len(header) + sum(len(b) + 1 for b in body) + len(line) + 1 > max_chars:
            chunks.append(Chunk("\n".join([header] + body), page, page, [label], kind="table"))
            body = []
        body.append(line[: max(0, max_chars - len(header) - 1)])
    if body:
        chunks.append(Chunk("\n".join([header] + body), page, page, [label], kind="table"))
    return chunks


def chunk_document(pages: list[str], tables: list[tuple[int | None, list[list[str]]]], *,
                   max_chars: int = 1800, overlap: int = 200, has_pages: bool = True) -> list[Chunk]:
    out = chunk_text(pages, max_chars=max_chars, overlap=overlap, has_pages=has_pages,
                     min_chars=min(300, max_chars // 2))
    for page, rows in tables:
        out.extend(chunk_table(rows, page, max_chars=max_chars))
    return out
