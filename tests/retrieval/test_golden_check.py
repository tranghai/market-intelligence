"""Golden set files and the check logic, without a database."""
import unittest
from datetime import date

from mi.entrypoints.settings import GOLDEN_DIR, REGISTRY_DIR
from mi.entrypoints.yaml_files import read_yaml
from mi.retrieval.application import golden_check


def golden(name):
    return golden_check.check_ids(read_yaml(GOLDEN_DIR / name))


class GoldenSetTest(unittest.TestCase):
    def test_file_shape(self):
        data = golden("export_w1.yaml")
        codes = set()
        for f in REGISTRY_DIR.glob("*.yaml"):
            for d in read_yaml(f).get("datasets", []) or []:
                codes.add(d.get("dataset_code"))
        codes |= {"VN_MOIT_XNK_ANNUAL_REPORT"}   # added by the baseline loader, not the registry
        for q in data["questions"]:
            self.assertIn("answer", q, q["id"])
            for c in q.get("checks", []):
                for key in ("dataset", "partner", "commodity", "start", "end", "usd"):
                    self.assertIn(key, c, (q["id"], c))
                self.assertIn(c["dataset"], codes, q["id"])
                self.assertIsNotNone(golden_check.query_args(c)["period_from"])

    def test_2026_against_2025_uses_equal_periods(self):
        """Each same-period question checks both years, over the same months."""
        qs = {q["id"]: q for q in golden("export_w1.yaml")["questions"]}
        self.assertEqual(len(qs), 17)
        for qid in ("EXP-13", "EXP-14", "EXP-15"):
            ends = {}
            for c in qs[qid]["checks"]:
                ends.setdefault((c["partner"], c["commodity"]), set()).add((c["start"].year, c["end"].month))
            for key, seen in ends.items():
                self.assertEqual(seen, {(2026, 11), (2025, 11)}, (qid, key))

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

    def test_judge_an_indicator(self):
        check = {"dataset": "X", "indicator": "PORT_CONTAINER_TEU", "start": "2024-01-01", "end": "2024-12-31", "value": 30}
        row = {"period_start": "2024-01-01", "period_end": "2024-12-31", "dimensions": {}, "value": 30, "evidence_id": "e"}
        self.assertEqual(golden_check.query_args(check)["metric"], "PORT_CONTAINER_TEU")
        self.assertEqual(golden_check.judge(check, [row])["state"], "PASS")
        self.assertEqual(golden_check.judge(check, [{**row, "value": 31}])["state"], "DIFF")
        self.assertEqual(golden_check.judge(check, [{**row, "period_end": "2024-11-30"}])["state"], "MISSING")

    def test_run_marks_pending(self):
        data = {"questions": [{"id": "A", "pending": "no texts"},
                              {"id": "B", "checks": [{"dataset": "X", "partner": "USA", "commodity": "TOTAL",
                                                      "start": "2025-01-01", "end": "2025-12-31", "usd": 5}]}]}
        res = golden_check.run(data, lambda **kw: {"rows": []})
        self.assertEqual([r["state"] for r in res], ["PENDING", "MISSING"])

    def test_fta_file(self):
        reg = {t["doc_number"] for t in read_yaml(REGISTRY_DIR / "legal_register.yaml")["texts"]}
        data = golden("fta_w1.yaml")
        self.assertEqual(len(data["questions"]), 15)
        for q in data["questions"]:
            self.assertIsInstance(q["as_of"], date, q["id"])
            self.assertTrue(q["answer"], q["id"])
            for d in q["expected_doc_numbers"]:
                self.assertIn(d, reg, q["id"])

    def test_judge_retrieval(self):
        q = {"id": "F", "as_of": "2026-12-22", "expected_doc_numbers": ["14/2026/TT-BCT", "11/2020/TT-BCT"]}
        status = lambda d, day: {"14/2026/TT-BCT": "in_force", "11/2020/TT-BCT": "expired"}[d]  # noqa: E731
        hit = {"doc_number": "14/2026/TT-BCT", "legal_status": "in_force"}
        self.assertEqual(golden_check.judge_retrieval(q, [hit], status, lambda d: True)["state"], "PASS")
        self.assertEqual(golden_check.judge_retrieval(q, [], status, lambda d: True)["state"], "MISS")
        self.assertEqual(golden_check.judge_retrieval(q, [hit], status, lambda d: False)["state"], "NOT_LOADED")
        two = {**q, "expected_doc_numbers": ["03/2019/TT-BCT", "06/2020/TT-BCT"]}
        res = golden_check.judge_retrieval(two, [{"doc_number": "03/2019/TT-BCT"}], lambda d, day: "in_force",
                                           lambda d: True)
        self.assertEqual((res["state"], res["missing"]), ("PARTIAL", ["06/2020/TT-BCT"]))

    def test_run_retrieval_states(self):
        data = {"questions": [{"id": "A", "as_of": "2026-12-22", "question": "x", "expected_doc_numbers": []},
                              {"id": "B", "as_of": "2026-12-22", "question": "x",
                               "expected_doc_numbers": ["02/2021/TT-BCT"]}]}
        self.assertEqual([r["state"] for r in golden_check.run(data, lambda **kw: {"rows": []})],
                         ["MANUAL", "SKIPPED"])
        res = golden_check.run(data, lambda **kw: {"rows": []},
                               retrieval=golden_check.RetrievalCheck(
                                   search=lambda question, day: [{"doc_number": "02/2021/TT-BCT"}],
                                   status=lambda d, day: "in_force", loaded=lambda d: True))
        self.assertEqual([r["state"] for r in res], ["MANUAL", "PASS"])


if __name__ == "__main__":
    unittest.main()
