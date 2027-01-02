"""Planning a brief and summing it up, with a model made up here. All figures are invented."""
import unittest
from datetime import UTC, date, datetime

from mi.agents.report.application.brief_editor import BriefEditor
from mi.agents.report.domain.outline_check import cannot_be_answered
from mi.agents.report.domain.summary_check import dropped_caveats, problems_in
from mi.harness.application.brief import Outline, Section, SubQuestion, SummaryPoint, TopicRefused
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun

COFFEE = "Trị giá xuất khẩu cà phê 11 tháng đầu năm 2026 đạt 7.551,5 triệu USD, giảm 5,3% so với cùng kỳ năm 2025."
TODAY = date(2027, 1, 1)


def section(text, caveat=""):
    now = datetime.now(UTC)
    reply = Reply([text] if text else [], [], [], caveats={text: caveat} if caveat else {})
    return Section("Cà phê", FinishedRun("b", "?", reply, None, [], {}, now, now))


class FakeTools:
    """Knows coffee and four countries."""

    def call(self, tool, **args):
        if tool == "find_codes":
            return {kind: [{"matched": name} for name in names if name.lower() in args["text"].lower()]
                    for kind, names in (("commodities", ["cà phê"]), ("partners", ["Đức", "Hoa Kỳ", "Nhật Bản", "Ý"]))}
        row = {"publisher": "Hải quan", "trade_to": None, "indicator_to": None, "documents": 0}
        return [row | {"name": "Trade", "trade_to": "2026-11-30"}, row | {"name": "FTA", "documents": 9}, row | {"name": "Web"}]


class FakeModel:
    """outlines: the questions of each draft; the last one is given again."""

    def __init__(self, *outlines, drafts=()):
        self.outlines, self.drafts, self.coverage, self.problems = list(outlines) or [()], list(drafts), None, []

    def outline(self, topic, today, coverage, problems):
        self.coverage = coverage
        self.problems.append(problems)
        return Outline("Cà phê", tuple(self.outlines.pop(0) if len(self.outlines) > 1 else self.outlines[0]))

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


class DroppedCaveatTest(unittest.TestCase):
    """The line and the remark are those of registry/sector_figures.yaml; the summary of 1 January 2027 left the remark out."""
    REMARK = "Bài ghi là cảng biển, nhưng không khớp 960 triệu tấn của 2025: không so hai năm từ hai số này."
    LINE = "- Khối lượng hàng hóa thông qua cảng biển, năm 2026: 1,248 tỷ tấn, tăng 14% so với cùng kỳ (Cục Hàng hải; Số ước tính. ...)."

    def dropped(self, sentence):
        return dropped_caveats(sentence, {self.LINE: f"Số ước tính. {self.REMARK}"})

    def test_what_the_sentence_leaves_out_is_found(self):
        self.assertEqual(self.dropped("Hàng qua cảng biển năm 2026 ước đạt 1,248 tỷ tấn, tăng 14% (số ước tính)."), self.REMARK)
        self.assertEqual(self.dropped("Hàng qua cảng biển năm 2026 tăng 14%."), f"Số ước tính. {self.REMARK}")

    def test_figures_of_another_line_need_no_remark(self):
        self.assertEqual(self.dropped("Container năm 2026 đạt 36,9 triệu TEU, tăng 9,2%."), "")
        self.assertEqual(self.dropped("11 tháng đầu năm 2026, xuất khẩu đạt 564,70 tỷ USD."), "")


class CannotBeAnsweredTest(unittest.TestCase):
    """The first questions are those of the two outlines of 1 January 2027 that only the web could answer."""
    UNTIL = date(2026, 11, 30)

    def why_not(self, question, goods=(), markets=()):
        return " ".join(cannot_be_answered(question, goods, markets, self.UNTIL, 3))

    def test_what_the_trade_tables_cannot_tell_is_named(self):
        for question, goods, markets, said in (
                ("Lượng xuất khẩu của cà phê Robusta và cà phê Arabica 11 tháng đầu năm 2026?", ["cà phê"], [], "Robusta, Arabica"),
                ("Giá bình quân xuất khẩu cà phê theo tháng trong 11 tháng đầu năm 2026, tháng nào cao nhất?", ["cà phê"], [], "từng tháng"),
                ("Trị giá xuất khẩu của các nhóm cà phê (cà phê không rang, cà phê giải caffeine) 11 tháng năm 2026?", ["cà phê"], [],
                 "cà phê không rang, cà phê giải caffeine"),
                ("11 tháng đầu năm 2026, xuất khẩu điện tử, dệt may, gỗ, thủy sản, nông sản?",
                 ["điện tử", "dệt may", "gỗ", "thủy sản"], [], "quá 3 cặp"),
                ("11 tháng đầu năm 2026, xuất khẩu sang Trung Quốc, EU, ASEAN?", [], ["Trung Quốc"], "EU, ASEAN"),
                ("Tổng trị giá xuất khẩu, nhập khẩu của Việt Nam năm 2026?", [], [], "“11 tháng đầu năm 2026”")):
            self.assertIn(said, self.why_not(question, goods, markets), question)

    def test_what_can_be_answered_passes(self):
        for question, goods, markets in (
                ("Trị giá, lượng và giá bình quân xuất khẩu cà phê của Việt Nam trong 11 tháng đầu năm 2026?", ["cà phê"], []),
                ("5 thị trường mua cà phê Việt Nam nhiều nhất 11 tháng đầu năm 2026?", ["cà phê"], []),
                ("Xuất khẩu sang Hoa Kỳ, Trung Quốc và Nhật Bản 11 tháng đầu năm 2026?", [], ["Hoa Kỳ", "Trung Quốc", "Nhật Bản"]),
                ("Xuất khẩu, nhập khẩu và cán cân thương mại 11 tháng đầu năm 2026?", [], []),
                ("Khu vực FDI chiếm bao nhiêu phần trăm xuất khẩu tháng 11/2026?", [], []),
                ("Xuất khẩu cà phê cả năm 2025?", ["cà phê"], []),
                ("Nhập khẩu xăng dầu các loại và ô tô nguyên chiếc 11 tháng năm 2026?", ["xăng dầu", "ô tô"], []),
                ("Quy tắc xuất xứ cho cà phê (mã HS 0901) xuất khẩu sang EU theo EVFTA?", ["cà phê"], []),
                ("Năm 2026, tổng GMV trên 4 sàn Shopee, TikTok Shop, Lazada, Tiki?", [], [])):
            self.assertEqual(self.why_not(question, goods, markets), "", question)


class BriefEditorTest(unittest.TestCase):
    TOTAL = SubQuestion("Tổng quan", "Xuất khẩu cà phê 11 tháng đầu năm 2026?")
    KINDS = SubQuestion("Loại", "Xuất khẩu cà phê Robusta và Arabica 11 tháng đầu năm 2026?")
    MARKETS = SubQuestion("Thị trường", "5 thị trường mua cà phê nhiều nhất 11 tháng đầu năm 2026?")

    def outline(self, model):
        return BriefEditor(FakeTools(), model, 3).outline("cà phê", TODAY).parts

    def test_a_question_that_cannot_be_answered_is_planned_again(self):
        model = FakeModel([self.TOTAL, self.KINDS], [self.TOTAL, self.MARKETS])
        self.assertEqual(self.outline(model), (self.TOTAL, self.MARKETS))
        self.assertIn("Robusta, Arabica", model.problems[1][0])

    def test_a_question_that_stays_unanswerable_is_left_out(self):
        self.assertEqual(self.outline(FakeModel([self.TOTAL, self.KINDS])), (self.TOTAL,))
        self.assertEqual(self.outline(FakeModel([self.TOTAL, self.KINDS], [])), (self.TOTAL,))

    def test_an_outline_of_such_questions_alone_is_kept(self):
        self.assertEqual(self.outline(FakeModel([self.KINDS])), (self.KINDS,))

    def test_a_figure_keeps_its_caveat_in_the_summary(self):
        text = "Hàng qua cảng biển năm 2026: 1,248 tỷ tấn."
        model = FakeModel(drafts=[[SummaryPoint("Cảng biển đạt 1,248 tỷ tấn.", (2,))]])
        point, = BriefEditor(FakeTools(), model, 3).summary("cảng", [section(COFFEE), section(text, "Không so với 2025.")])
        self.assertEqual(point.caveat, "Không so với 2025.")

    def test_the_model_plans_from_what_is_loaded(self):
        question = SubQuestion("Tổng quan", "Xuất khẩu cà phê 11 tháng năm 2026?")
        model = FakeModel([question, question, SubQuestion("Trống", " ")])
        outline = BriefEditor(FakeTools(), model, 3).outline("cà phê", TODAY)
        self.assertEqual(outline.parts, (question,))
        self.assertEqual(model.coverage, ["Trade (Hải quan): số liệu đến 2026-11-30", "FTA (Hải quan): văn bản"])

    def test_a_topic_without_a_question_is_refused(self):
        with self.assertRaises(TopicRefused):
            BriefEditor(FakeTools(), FakeModel(), 3).outline("giá vàng", TODAY)

    def test_a_wrong_sentence_is_written_again(self):
        right, wrong = SummaryPoint("Cà phê giảm 5,3%.", (1,)), SummaryPoint("Cà phê tăng 9%.", (1,))
        model = FakeModel(drafts=[[wrong], [right]])
        self.assertEqual(BriefEditor(FakeTools(), model, 3).summary("cà phê", [section(COFFEE)]), (right,))
        self.assertIn("tăng 9%", model.problems[1][0])

    def test_a_sentence_that_stays_wrong_is_left_out(self):
        right, wrong = SummaryPoint("Cà phê giảm 5,3%.", (1,)), SummaryPoint("Cà phê giảm 5,3%.", (2,))
        model = FakeModel(drafts=[[right, wrong], [wrong]])
        self.assertEqual(BriefEditor(FakeTools(), model, 3).summary("cà phê", [section(COFFEE), section("")]), (right,))

    def test_nothing_is_written_about_nothing(self):
        self.assertEqual(BriefEditor(FakeTools(), FakeModel(), 3).summary("cà phê", [section("")]), ())


if __name__ == "__main__":
    unittest.main()
