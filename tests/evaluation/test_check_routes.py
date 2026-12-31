"""The check of the first reading, with an invented reader; the golden file is the real one."""
import unittest

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import GOLDEN_DIR
from mi.entrypoints.yaml_files import read_yaml
from mi.evaluation.application.check_routes import check_routes
from mi.harness.application.agent import Handover
from mi.harness.application.ports import ModelUnavailable


class CheckRoutesTest(unittest.TestCase):
    def test_agents_and_industries_must_both_be_right(self):
        def read(question):
            if question == "lỗi":
                raise ModelUnavailable("429")
            return {"figures": Handover("", {"FNB": "", "MARITIME": ""})}
        both, one = {"figures": frozenset({"MARITIME", "FNB"})}, {"figures": frozenset({"FNB"})}
        checked = list(check_routes({"đủ": both, "thừa": one, "ngoài": {}, "lỗi": both}, read))
        self.assertEqual([c.is_right for c in checked], [True, False, False, False])
        self.assertEqual((checked[3].got, checked[3].error), (None, "429"))

    def test_the_golden_file_names_agents_and_industries_that_exist(self):
        questions = read_yaml(GOLDEN_DIR / "routes_w2.yaml")["questions"]
        self.assertEqual(len({q["question"] for q in questions}), len(questions))
        for q in questions:
            self.assertLessEqual(set(q["expect"]), set(bootstrap.AGENTS), q)
            self.assertLessEqual(set(q["expect"].get("figures", [])), set(bootstrap.industries()), q)


if __name__ == "__main__":
    unittest.main()
