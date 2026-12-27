"""Where files are kept."""
from __future__ import annotations

from typing import Any, Protocol


class StoreUnavailable(RuntimeError):
    """The raw store cannot be reached, usually because Docker is not running."""


class ObjectStore(Protocol):
    """Original files as downloaded."""
    bucket: str

    def exists(self, key: str) -> bool: ...

    def put(self, key: str, data: bytes, content_type: str) -> None: ...


class TableFolder(Protocol):
    """The folder with the downloaded Customs tables and the progress of the download."""
    progress: dict[str, Any]          # requests (per day), missing, urls, loaded, settled

    def exists(self, name: str) -> bool: ...

    def read(self, name: str) -> bytes: ...

    def write(self, name: str, data: bytes) -> None: ...

    def path(self, name: str) -> str: ...

    def save_progress(self) -> None: ...
