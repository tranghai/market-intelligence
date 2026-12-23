"""Where raw files go: the <prefix>-raw bucket in MinIO, or a local folder for tests.
Draft by Claude, 2026-12-21."""
from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Protocol


class ObjectStore(Protocol):
    bucket: str

    def exists(self, key: str) -> bool: ...

    def put(self, key: str, data: bytes, content_type: str) -> None: ...


class LocalStore:
    """Files under a folder, same keys as the bucket. For tests and dry runs."""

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


class StoreUnavailable(RuntimeError):
    """The raw store cannot be reached, usually because Docker is not running."""


class MinioStore:
    """MinIO (or any S3 API) through the minio package. Credentials come from .env."""

    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str, secure: bool = False):
        from minio import Minio  # imported here so tests without MinIO need no package
        from urllib3.exceptions import HTTPError
        self._client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure)
        self.bucket = bucket
        try:
            found = self._client.bucket_exists(bucket)
        except HTTPError as exc:
            raise StoreUnavailable(f"không kết nối được MinIO ở {endpoint}. Mở Docker Desktop, chạy "
                                   "'docker compose up -d' ở thư mục repo, rồi chạy lại") from exc
        if not found:
            raise RuntimeError(f"bucket {bucket} does not exist; create it in the MinIO console (docs/RUN.md)")

    def exists(self, key: str) -> bool:
        from minio.error import S3Error
        try:
            self._client.stat_object(self.bucket, key)
            return True
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchObject"):
                return False
            raise

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(self.bucket, key, io.BytesIO(data), length=len(data), content_type=content_type)


def store_from_env(env: dict[str, str] | None = None) -> ObjectStore:
    """MI_RAW_STORE=minio (default) or local; see .env.example."""
    env = dict(os.environ) if env is None else env
    bucket = f"{env.get('MI_BUCKET_PREFIX', 'mi')}-raw"
    kind = (env.get("MI_RAW_STORE") or "minio").lower()
    if kind == "local":
        return LocalStore(env.get("MI_LOCAL_RAW_DIR") or "data/raw_store", bucket)
    if kind != "minio":
        raise ValueError(f"MI_RAW_STORE={kind!r}; use minio or local")
    endpoint = env.get("MI_MINIO_ENDPOINT") or f"localhost:{env.get('MINIO_API_PORT', '9000')}"
    user, pw = env.get("MINIO_ROOT_USER"), env.get("MINIO_ROOT_PASSWORD")
    if not user or not pw:
        raise ValueError("MINIO_ROOT_USER and MINIO_ROOT_PASSWORD must be set in .env")
    return MinioStore(endpoint, user, pw, bucket, secure=endpoint.startswith("https"))
