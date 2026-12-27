"""Every connector name in the registry, seeds and migrations has a class."""
import re
import unittest

from mi.data_pipeline.infrastructure.sources import CONNECTORS, connector_for
from mi.entrypoints.settings import REPO_ROOT


class ConnectorNamesTest(unittest.TestCase):
    def test_every_name_is_known(self):
        files = [*(REPO_ROOT / "registry").glob("*.yaml"), *(REPO_ROOT / "db").rglob("*.sql")]
        names = {n for f in files for n in re.findall(r"mi\.connectors\.\w+:\w+", f.read_text(encoding="utf-8"))}
        self.assertEqual(names, set(CONNECTORS))

    def test_unknown_name_is_refused(self):
        with self.assertRaisesRegex(ValueError, "os:system"):
            connector_for("os:system")


if __name__ == "__main__":
    unittest.main()
