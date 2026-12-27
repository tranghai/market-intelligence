"""Files in local folders."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class LocalStore:
    """Raw files under a folder, with the same keys as the bucket. For tests and dry runs."""

    def __init__(self, root: str | Path, bucket: str = "mi-raw"):
        self.root = Path(root)
        self.bucket = bucket

    def _path(self, key: str) -> Path:
        p = (self.root / self.bucket / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError(f"object key leaves the store: {key}")
        return p

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


class LocalTableFolder:
    """Downloaded Customs tables, with progress.json next to them."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._progress_file = self.root / "progress.json"
        self.progress: dict[str, Any] = {"requests": {}, "missing": [], "urls": {}, "loaded": [], "settled": []}
        if self._progress_file.exists():
            self.progress.update(json.loads(self._progress_file.read_text(encoding="utf-8")))

    def exists(self, name: str) -> bool:
        return (self.root / name).exists()

    def read(self, name: str) -> bytes:
        return (self.root / name).read_bytes()

    def write(self, name: str, data: bytes) -> None:
        (self.root / name).write_bytes(data)

    def path(self, name: str) -> str:
        return str(self.root / name)

    def save_progress(self) -> None:
        self._progress_file.write_text(json.dumps(self.progress, ensure_ascii=False, indent=1), encoding="utf-8")
