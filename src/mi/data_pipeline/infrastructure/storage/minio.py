"""Raw files in MinIO, or any S3 API, through the minio package."""
from __future__ import annotations

import io

from minio import Minio
from minio.error import S3Error
from urllib3.exceptions import HTTPError

from mi.data_pipeline.application.ports.storage import StoreUnavailable


class MinioStore:
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str, secure: bool = False):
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
        try:
            self._client.stat_object(self.bucket, key)
            return True
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchObject"):
                return False
            raise

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(self.bucket, key, io.BytesIO(data), length=len(data), content_type=content_type)
