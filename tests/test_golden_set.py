"""Golden set file shape and the check logic, without a database. Draft by Claude, 2026-12-22."""
import unittest
from pathlib import Path

import yaml

from mi.eval import golden_check

REGISTRY = Path(__file__).resolve().parents[1] / "registry"


class GoldenSetTest(unittest.TestCase):
    def test_file_shape(self):
        data = golden_check.load(golden_check.DEFAULT_FILE)
        codes = set()
        for f in REGISTRY.glob("*.yaml"):
            for d in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("datasets", []) or []:
                codes.add(d.get("dataset_code"))
        codes |= {"VN_MOIT_XNK_ANNUAL_REPORT"}   # added by the baseline loader, not the registry
        for q in data["questions"]:
            self.assertIn("answer", q, q["id"])
            for c in q.get("checks", []):
                for key in ("dataset", "partner", "commodity", "start", "end", "usd"):
                    self.assertIn(key, c, (q["id"], c))
                self.assertIn(c["dataset"], codes, q["id"])
                self.assertIsNotNone(golden_check.query_args(c)["period_from"])

    def test_judge(self):
        check = {"dataset": "X", "partner": "USA", "commodity": "COFFEE", "start": "2025-01-01",
                 "end": "2025-12-31", "usd": 1000, "kg": 50}
        row = {"period_start": "2025-01-01", "period_end": "2025-12-31", "dimensions": {}, "value_usd": 1000,
               "net_weight_kg": 50, "is_preliminary": False, "evidence_id": "e"}
        self.assertEqual(golden_check.judge(check, [row])["state"], "PASS")
        self.assertEqual(golden_check.judge(check, [{**row, "value_usd": 1100}])["state"], "DIFF")
        self.assertEqual(golden_check.judge(check, [{**row, "dimensions": {"ytd_months": 4}}])["state"], "MISSING")
        self.assertEqual(golden_check.judge({**check, "dimensions": {"ytd_months": 4}},
                                            [{**row, "dimensions": {"ytd_months": 4}}])["state"], "PASS")

    def test_run_marks_pending(self):
        data = {"questions": [{"id": "A", "pending": "no texts"},
                              {"id": "B", "checks": [{"dataset": "X", "partner": "USA", "commodity": "TOTAL",
                                                      "start": "2025-01-01", "end": "2025-12-31", "usd": 5}]}]}
        res = golden_check.run(data, lambda **kw: {"rows": []})
        self.assertEqual([r["state"] for r in res], ["PENDING", "MISSING"])


if __name__ == "__main__":
    unittest.main()
