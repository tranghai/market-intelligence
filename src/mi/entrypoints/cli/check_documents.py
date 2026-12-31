"""Check that every text is where a search can find it: the files on disk, the database, and Qdrant itself.

  python -m mi check-documents                              # database against Qdrant
  python -m mi check-documents --folder data/docs/fta       # also: is every file in the folder loaded, unchanged?

Changes nothing. Exit code 0 when nothing is missing."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from mi.data_pipeline.application.check_documents import DocumentCheck, check_documents
from mi.data_pipeline.infrastructure.parsing.text import CONTENT_TYPES
from mi.data_pipeline.infrastructure.postgres.connection import connect_ingest
from mi.data_pipeline.infrastructure.postgres.loaded_texts import PostgresLoadedTexts
from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings

NOT_TEXTS = {"sources.txt"}           # the addresses the files came from


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--folder", type=Path, help="files that must be loaded")


def run(args: argparse.Namespace, settings: Settings) -> int:
    with connect_ingest(settings.ingest_dsn) as conn:
        texts = PostgresLoadedTexts(conn).current()
    files = _texts_in(args.folder) if args.folder else {}
    report = check_documents(texts, bootstrap.vector_index(settings), files)
    for check in report.checks:
        print(_line(check, with_file=bool(args.folder)))
    for name in report.files_not_loaded:
        print(f"THIẾU  {name}: có trên đĩa, chưa nạp (hoặc file đã đổi sau khi nạp)")
    if report.unknown_points:
        print(f"THỪA   {report.unknown_points} đoạn trong Qdrant không thuộc văn bản nào đang dùng")
    chunks = sum(len(check.text.chunk_ids) for check in report.checks)
    print(f"\nVăn bản {len(texts)} | đoạn trong database {chunks} | tìm được trong Qdrant "
          f"{sum(check.in_index for check in report.checks)} | {'ĐỦ' if report.complete else 'CHƯA ĐỦ'}")
    return 0 if report.complete else 1


def _texts_in(folder: Path) -> dict[str, str]:
    """Names by the SHA-256 of the content."""
    return {hashlib.sha256(path.read_bytes()).hexdigest(): path.name for path in folder.iterdir()
            if path.suffix.lower() in CONTENT_TYPES and path.name not in NOT_TEXTS}


def _line(check: DocumentCheck, *, with_file: bool) -> str:
    text = check.text
    state = "XEM" if check.problems else "ĐỦ"
    line = (f"{state:6} {text.dataset_code:20} {text.doc_number or '-':16} {text.title}: "
            f"{len(text.chunk_ids)} đoạn, Qdrant {check.in_index}")
    if with_file:
        line += f", file {check.file or 'không có trong thư mục'}"
    return line + (f" <- {'; '.join(check.problems)}" if check.problems else "")
