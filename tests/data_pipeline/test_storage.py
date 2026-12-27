"""Raw files."""
import unittest

from mi.data_pipeline.application.ports.storage import StoreUnavailable
from mi.entrypoints.bootstrap import raw_store
from mi.entrypoints.settings import RawStoreSettings


class StoreTest(unittest.TestCase):
    def test_minio_down_is_one_clear_line(self):
        env = {"MI_MINIO_ENDPOINT": "localhost:1", "MINIO_ROOT_USER": "u", "MINIO_ROOT_PASSWORD": "p"}
        with self.assertRaisesRegex(StoreUnavailable, "MinIO"):
            raw_store(RawStoreSettings.from_env(env))


if __name__ == "__main__":
    unittest.main()
