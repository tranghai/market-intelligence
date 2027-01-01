"""Planning a brief and summing it up, with a model made up here. All figures are invented."""
import unittest
from datetime import UTC, date, datetime

from mi.agents.report.application.brief_editor import BriefEditor
from mi.agents.report.domain.summary_check import problems_in
from mi.harness.application.brief import Outline, Section, SubQuestion, SummaryPoint, TopicRefused
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun

COFFEE = "Trị giá xuất khẩu cà phê 11 tháng đầu năm 2026 đạt 7.551,5 triệu USD, giảm 5,3% so với cùng kỳ năm 2025."
TODAY = date(2027, 1, 1)


def section(text):
    now = datetime.now(UTC)
    reply = Reply([text] if text else [], [], [])
    return Section("Cà phê", FinishedRun("b", "?", reply, None, [], {}, now, now))


class FakeTools:
    def call(self, tool, **args):
        row = {"publisher": "Hải quan", "trade_to": None, "indicator_to": None, "documents": 0}
        return [row | {"name": "Trade", "trade_to": "2026-11-30"}, row | {"name": "FTA", "documents": 9}, row | {"name": "Web"}]


class FakeModel:
    def __init__(self, parts=(), drafts=()):
        self.parts, self.drafts, self.coverage, self.problems = parts, list(drafts), None, []

    def outline(self, topic, today, coverage):
        self.coverage = coverage
        return Outline("Cà phê", tuple(self.parts))

    def summary(self, topic, sections, problems):
        self.problems.append(problems)
        return self.drafts.pop(0)


class SummaryCheckTest(unittest.TestCase):
    def test_a_sentence_of_the_section_passes(self):
        self.assertEqual(problems_in("Cà phê đạt 7.551,5 triệu USD, giảm 5,3%.", [COFFEE]), [])

    def test_what_the_section_does_not_say_is_refused(self):
        for sentence in ("Cà phê giảm 6%.", "Cà phê tăng 5,3%.", "Cà phê giảm 5,3% do giá.", "Cà phê đạt 7.551,5 tỷ USD.",
                         "EVFTA giúp cà phê giảm 5,3%."):
            self.assertTrue(problems_in(sentence, [COFFEE]), sentence)

    def test_a_section_without_text_proves_nothing(self):
        self.assertTrue(problems_in("Cà phê giảm.", [""]))


class BriefEditorTest(unittest.TestCase):
    def test_the_model_plans_from_what_is_loaded(self):
        question = SubQuestion("Tổng quan", "Xuất khẩu cà phê 11 tháng năm 2026?")
        model = FakeModel([question, question, SubQuestion("Trống", " ")])
        outline = BriefEditor(FakeTools(), model).outline("cà phê", TODAY)
        self.assertEqual(outline.parts, (question,))
        self.assertEqual(model.coverage, ["Trade (Hải quan): số liệu đến 2026-11-30", "FTA (Hải quan): văn bản"])

    def test_a_topic_without_a_question_is_refused(self):
        with self.assertRaises(TopicRefused):
            BriefEditor(FakeTools(), FakeModel()).outline("giá vàng", TODAY)

    def test_a_wrong_sentence_is_written_again(self):
        right, wrong = SummaryPoint("Cà phê giảm 5,3%.", (1,)), SummaryPoint("Cà phê tăng 9%.", (1,))
        model = FakeModel(drafts=[[wrong], [right]])
        self.assertEqual(BriefEditor(FakeTools(), model).summary("cà phê", [section(COFFEE)]), (right,))
        self.assertIn("tăng 9%", model.problems[1][0])

    def test_a_sentence_that_stays_wrong_is_left_out(self):
        right, wrong = SummaryPoint("Cà phê giảm 5,3%.", (1,)), SummaryPoint("Cà phê giảm 5,3%.", (2,))
        model = FakeModel(drafts=[[right, wrong], [wrong]])
        self.assertEqual(BriefEditor(FakeTools(), model).summary("cà phê", [section(COFFEE), section("")]), (right,))

    def test_nothing_is_written_about_nothing(self):
        self.assertEqual(BriefEditor(FakeTools(), FakeModel()).summary("cà phê", [section("")]), ())


if __name__ == "__main__":
    unittest.main()
