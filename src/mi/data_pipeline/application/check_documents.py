"""Whether every text that was collected can be found: file -> database -> vector index.

The database notes when a chunk was indexed (indexed_at), but the index can lose or keep points on its own; so the
points are read from the index itself."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from mi.data_pipeline.application.ports.documents import LoadedText
from mi.shared.application.ports.vector_index import VectorIndex

SEARCHABLE = "APPROVED"               # searches keep only points with this licence


@dataclass
class DocumentCheck:
    text: LoadedText
    file: str | None                  # None: loaded from an address, or no folder given
    in_index: int                     # chunks a search can find
    problems: list[str] = field(default_factory=list)


@dataclass
class DocumentsReport:
    checks: list[DocumentCheck]
    files_not_loaded: list[str]
    unknown_points: int               # in the index, but of no current text: a search may still return them

    @property
    def complete(self) -> bool:
        return not (self.files_not_loaded or self.unknown_points or any(c.problems for c in self.checks))


def check_documents(texts: list[LoadedText], index: VectorIndex, files: Mapping[str, str]) -> DocumentsReport:
    """files: name by the SHA-256 of the content."""
    points = index.licences()
    checks = [_check(text, points, files.get(text.sha256)) for text in texts]
    known = {chunk for text in texts for chunk in text.chunk_ids}
    loaded = {text.sha256 for text in texts}
    return DocumentsReport(checks, sorted(name for sha, name in files.items() if sha not in loaded),
                           len(points.keys() - known))


def _check(text: LoadedText, points: Mapping[str, str], file: str | None) -> DocumentCheck:
    in_index = sum(points.get(chunk) == SEARCHABLE for chunk in text.chunk_ids)
    check = DocumentCheck(text, file, in_index)
    if not text.chunk_ids:
        check.problems.append("không có đoạn chữ nào")
    if in_index < len(text.chunk_ids):
        check.problems.append(f"thiếu {len(text.chunk_ids) - in_index} đoạn trong Qdrant")
    if text.pages_without_text:
        check.problems.append(f"{text.pages_without_text} trang không có chữ")
    return check
