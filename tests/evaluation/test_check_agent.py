"""Grading and costs. The answers and prices are made up; the golden files are the real ones."""
import argparse
import io
import re
import tempfile
import unittest
from contextlib import contextmanager, redirect_stdout
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

from mi.entrypoints.cli.agent_check import golden_questions, run
from mi.entrypoints.settings import Settings
from mi.evaluation.application.check_agent import CheckedAnswer, GoldenQuestion, Verdict, check_agent
from mi.evaluation.domain.cost import Price, Workload, business
from mi.evaluation.domain.grading import Expected, grade
from mi.harness.application.ports import OutOfTime
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import Step, ToolUse

DAY = date(2026, 12, 29)


class GradeTest(unittest.TestCase):
    EXPECTED = Expected(must=("5,3%", "sơ bộ|ước tính"), must_not=("4 thị trường",))

    def outcome(self, text, expected=EXPECTED, answered=True):
        return grade(text, expected, answered=answered).outcome

    def test_every_sign_must_be_there_and_no_wrong_one(self):
        self.assertEqual(self.outcome("Giảm 5,3%, số ước tính."), "pass")
        self.assertEqual(grade("Giảm 5,3%.", self.EXPECTED, answered=True).missing, ("sơ bộ|ước tính",))
        self.assertEqual(self.outcome("Giảm 5,3%, số sơ bộ của 4 thị trường."), "wrong")

    def test_saying_that_data_is_missing_is_not_the_same_as_a_wrong_answer(self):
        self.assertEqual(self.outcome("Chưa có số liệu.", answered=False), "refused")

    def test_question_without_data_must_be_refused(self):
        expected = Expected(refuses=True)
        self.assertEqual(self.outcome("Chưa có.", expected, answered=False), "pass")
        self.assertEqual(self.outcome("23,5 tỷ USD.", expected), "wrong")

    def test_approved_answers_have_their_own_signs(self):
        for q in golden_questions(DAY):
            missing = [p for p in q.expected.must if not re.search(p, q.answer, re.I)]
            unwanted = [p for p in q.expected.must_not if re.search(p, q.answer, re.I)]
            self.assertEqual((missing, unwanted), ([], []), q.id)


class CheckAgentTest(unittest.TestCase):
    QUESTION = GoldenQuestion("FTA-1", "?", "Theo 14/2026.", "", DAY, Expected(must=("14/2026",)))

    def check(self, reply, judge=None):
        class Agent:
            steps = [Step("documents", datetime.now(UTC), 1, [ToolUse("search_documents", {}, 1, (), None, ("Điều 1",))])]

            def answer(self, question, today):
                if isinstance(reply, Exception):
                    raise reply
                return reply

            def tokens(self):
                return {"m": (10, 5)}

        @contextmanager
        def agent():
            yield Agent()
        return next(check_agent([self.QUESTION], agent, judge))

    def test_answer_is_graded_and_kept_with_what_it_read(self):
        got = self.check(Reply(["Theo 14/2026."], [], []), lambda q, text: Verdict(False, "thiếu"))
        self.assertEqual((got.outcome, got.contexts, got.tokens), ("pass", ["Điều 1"], {"m": (10, 5)}))
        self.assertEqual((got.judged_correct, got.judge_reason), (False, "thiếu"))

    def test_model_that_does_not_answer_is_neither_right_nor_wrong(self):
        got = self.check(OutOfTime("chưa trả lời xong trong 3 phút"), lambda q, text: self.fail("nothing to judge"))
        self.assertEqual((got.outcome, got.shown), ("failed", "chưa trả lời xong trong 3 phút"))

    def test_run_stops_when_the_model_is_down_and_keeps_what_it_has(self):
        silent = CheckedAnswer("FTA-1", "?", "a", "chưa trả lời", [], "failed", [], [], 180, {}, [], None, "")
        with tempfile.TemporaryDirectory() as folder, \
             mock.patch("mi.entrypoints.bootstrap.search_parts"), mock.patch("time.sleep") as wait, redirect_stdout(io.StringIO()) as out, \
             mock.patch("mi.entrypoints.cli.agent_check.check_agent", return_value=iter([silent] * 10)):
            keep = Path(folder) / "a.jsonl"
            code = run(argparse.Namespace(keep=keep, resume=False, only=None, judge=False), Settings.from_env({}))
            self.assertEqual((code, len(keep.read_text(encoding="utf-8").splitlines())), (1, 3))
        self.assertEqual(wait.call_count, 2)
        self.assertIn("DỪNG", out.getvalue())


class CostTest(unittest.TestCase):
    def test_price_is_for_a_million_tokens(self):
        self.assertEqual(Price("m", Decimal(2), Decimal(10)).of((1_000_000, 100_000)), Decimal(3))

    def test_saving_counts_only_usable_answers_and_the_time_to_review_all(self):
        work = Workload(100, Decimal(30), Decimal(6), Decimal("0.5"), Decimal(6), Decimal(10), Decimal(120))
        got = business(work, Decimal("0.1"))
        self.assertEqual((got.benefit_usd, got.running_usd), (Decimal(90), Decimal(20)))
        self.assertEqual(got.first_year_roi, Decimal(2))          # (90 * 12 - 360) / 360

    def test_at_the_break_even_time_the_first_year_pays_for_itself(self):
        def work(minutes):
            return Workload(100, minutes, Decimal(6), Decimal("0.5"), Decimal(6), Decimal(10), Decimal(120))
        even = business(work(Decimal(30)), Decimal("0.1")).break_even_minutes
        self.assertAlmostEqual(business(work(even), Decimal("0.1")).first_year_roi, 0)


if __name__ == "__main__":
    unittest.main()
