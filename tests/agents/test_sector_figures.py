"""Questions about industries, from what a model read in them to the lines shown. The figures are made up."""
import unittest
from datetime import date

from agents.test_question_to_answer import GOOD, NO_FIGURES, FakeModel
from agents.test_question_to_answer import FakeGateway as TradeGateway
from mi.agents.figures.application.figures_agent import figures_agent
from mi.agents.figures.domain.sector_question import AskedPeriod, Indicator, SectorPlan, sector_question
from mi.agents.figures.domain.trade_question import NotLoaded, PlanRejected
from mi.harness.application.agent import Task
from mi.harness.application.reply import Reply

TODAY = date(2026, 12, 31)
NOTHING = SectorPlan(())
TEU, SALES = "PORT_CONTAINER_TEU", "ECOM_PLATFORM_SALES"


def indicator(code, name, unit, sector, geos=("VNM",), growth=None):
    return {"code": code, "name": name, "unit": unit, "unit_name": unit, "definition": None, "sectors": [sector],
            "geos": list(geos), "growth": growth}


def figure(code, start, end, value, publisher="Cục Hàng hải", *, geo="VNM", released="2026-12-30", note=None):
    return {"metric": code, "geo": geo, "period_start": start, "period_end": end, "value": value, "publisher": publisher,
            "release_date": released, "is_estimate": False, "note": note, "evidence_id": f"{code}-{publisher}-{end}"}


INDICATORS = [indicator(TEU, "Container qua cảng", "TEU", "MARITIME", ("MYS", "VNM"), growth="TEU_GROWTH"),
              indicator(SALES, "Doanh số trên sàn", "VND_BN", "ECOMMERCE")]
FIGURES = [figure(TEU, "2025-01-01", "2025-12-31", 34_360_000),
           figure("TEU_GROWTH", "2025-01-01", "2025-12-31", 11),
           figure(TEU, "2026-01-01", "2026-11-30", 34_030_000, released="2026-11-30"),
           figure("TEU_GROWTH", "2026-01-01", "2026-11-30", -8.5),
           figure(TEU, "2026-01-01", "2026-11-30", 27_064_876, "Hiệp hội Cảng biển", note="Chỉ các cảng hội viên."),
           figure(TEU, "2026-11-01", "2026-11-30", 2_683_166, "Hiệp hội Cảng biển"),
           figure(TEU, "2025-01-01", "2025-12-31", 28_000_000, "World Bank", geo="MYS"),
           figure(SALES, "2026-07-01", "2026-09-30", 150_380, "Metric")]


class FakeGateway(TradeGateway):
    """The trade figures of the other tests as well."""

    def __init__(self, figures=FIGURES, **codes):
        super().__init__(**codes)
        self.figures = figures

    def call(self, tool, **args):
        if tool == "find_indicators":
            return [i for i in INDICATORS if set(i["sectors"]) & set(args["sectors"])]
        if tool == "query_metric" and "metric" in args:
            return {"rows": [f for f in self.figures if (f["metric"], f["geo"]) == (args["metric"], args["geo"])
                             and args["period_from"] <= f["period_end"] and f["period_start"] <= args["period_to"]]}
        return super().call(tool, **args)


def reply_to(question, labels, *drafts, sectors=NOTHING, gateway=None, **model):
    """labels: the industries, or each with the question about it alone."""
    labels = labels if isinstance(labels, dict) else dict.fromkeys(labels, "")
    model = FakeModel(*drafts, labels=labels, sector_plan=sectors, **model)
    agent, left, task = figures_agent(gateway or FakeGateway(markets={}), model), None, Task(question, question, TODAY, labels)
    for step in agent.steps:
        left = step(task, left)
        if isinstance(left, Reply):
            return left, model
    raise AssertionError("no reply after the last step")


class SectorFiguresTest(unittest.TestCase):
    def lines(self, *periods, question="?", labels=("MARITIME",), codes=(TEU,), every_year=False, **more):
        return reply_to(question, labels, sectors=SectorPlan(codes, periods, every_year), **more)[0]

    def test_each_source_has_its_line_with_its_own_growth_and_remark(self):
        reply = self.lines(AskedPeriod(2026, months=11))
        self.assertEqual(reply.lines, [
            "- Container qua cảng, 11 tháng đầu năm 2026: 34,03 triệu TEU, giảm 8,5% so với cùng kỳ (Cục Hàng hải; Số ước tính).",
            "- Container qua cảng, 11 tháng đầu năm 2026: 27,06 triệu TEU (Hiệp hội Cảng biển; Chỉ các cảng hội viên)."])
        self.assertIn("mỗi nguồn đếm một cách", reply.notes[0])
        self.assertEqual(reply.evidence[reply.lines[0]], (f"{TEU}-Cục Hàng hải-2026-11-30", "TEU_GROWTH-Cục Hàng hải-2026-11-30"))
        self.assertEqual(len(reply.sources), 3)
        self.assertEqual(reply.caveats, {reply.lines[1]: "Chỉ các cảng hội viên."})

    def test_a_period_nobody_has_gives_way_to_the_nearest_of_that_year_and_says_so(self):
        reply = self.lines(AskedPeriod(2026, months=10))
        self.assertEqual(len(reply.lines), 2)
        self.assertEqual(reply.notes[0], "Container qua cảng: chưa có số 10 tháng đầu năm 2026, nên lấy kỳ gần nhất của 2026.")

    def test_without_a_period_the_longest_of_the_newest_figures_is_shown(self):
        self.assertEqual([line.split(":")[0] for line in self.lines().lines], ["- Container qua cảng, 11 tháng đầu năm 2026"] * 2)

    def test_the_last_years_come_one_after_the_other(self):
        self.assertIn("năm 2025: 34,36 triệu TEU, tăng 11%", self.lines(every_year=True).lines[0])

    def test_a_country_the_question_names_is_put_beside_viet_nam(self):
        reply = self.lines(AskedPeriod(2025), gateway=FakeGateway(markets={"MYS": "Ma-lai-xi-a", "DEU": "Đức"}))
        self.assertEqual([line.split(",")[0] for line in reply.lines],
                         ["- Container qua cảng của Việt Nam", "- Container qua cảng của Ma-lai-xi-a"])

    def test_no_figure_at_all_is_left_to_the_web(self):
        reply = self.lines(AskedPeriod(2019))
        self.assertEqual((reply.lines, reply.not_loaded), ([], True))
        self.assertEqual(reply.notes, ["Container qua cảng: chưa có số năm 2019."])

    def test_quarter_and_amounts_are_written_as_the_sources_do(self):
        reply = self.lines(AskedPeriod(2026, quarter=3), labels=("ECOMMERCE",), codes=(SALES,))
        self.assertEqual(reply.lines, ["- Doanh số trên sàn, quý 3/2026: 150,38 nghìn tỷ đồng (Metric)."])


class SeveralIndustriesTest(unittest.TestCase):
    def test_only_the_indicators_of_the_industries_asked_about_are_offered(self):
        _, model = reply_to("?", ("MARITIME", "ECOMMERCE"), sectors=SectorPlan((TEU, SALES)))
        self.assertEqual(set(model.offered), {TEU, SALES})
        _, model = reply_to("?", ("ECOMMERCE",), sectors=SectorPlan((SALES,)))
        self.assertEqual(set(model.offered), {SALES})

    def test_foreign_trade_is_written_by_the_model_and_the_other_industry_follows_as_published(self):
        reply, model = reply_to("Xuất khẩu và container?", ("EXPORT", "MARITIME"), GOOD, gateway=FakeGateway(),
                                sectors=SectorPlan((TEU,), (AskedPeriod(2025),)))
        self.assertEqual(reply.lines[0], GOOD[0].text)
        self.assertIn("34,36 triệu TEU", reply.lines[1])
        self.assertNotIn("TEU", " ".join(model.told[0][0]))
        self.assertEqual(set(reply.evidence), set(reply.lines))

    def test_each_industry_is_planned_from_the_question_about_it_alone(self):
        trade, port = "11 tháng 2026, xuất khẩu cà phê sang Đức?", "11 tháng 2026, container qua cảng?"
        whole = "11 tháng 2026, xuất khẩu cà phê sang Đức và container qua cảng?"
        plan = SectorPlan((TEU,), (AskedPeriod(2026, months=11),))
        _, model = reply_to(whole, {"EXPORT": trade, "MARITIME": port}, GOOD, gateway=FakeGateway(), sectors=plan)
        self.assertEqual(model.planned, [trade, port])
        lost = {"EXPORT": "Xuất khẩu cà phê sang Đức?", "MARITIME": "Container năm 2026?"}      # the 11 months are gone
        _, model = reply_to(whole, lost, GOOD, gateway=FakeGateway(), sectors=plan)
        self.assertEqual(model.planned, [whole, whole])

    def test_an_industry_that_cannot_be_read_does_not_stop_the_other(self):
        reply, _ = reply_to("?", ("EXPORT", "MARITIME"), GOOD, gateway=FakeGateway())
        self.assertEqual(reply.lines, [GOOD[0].text])
        self.assertIn("Không có chỉ số ngành nào khớp với câu hỏi. Đang có: Container qua cảng.", reply.notes[-1])
        self.assertTrue(reply.partial)
        reply, _ = reply_to("?", ("EXPORT", "MARITIME"), plan=NO_FIGURES, sectors=SectorPlan((TEU,)))
        self.assertEqual((len(reply.lines), reply.not_loaded), (2, False))


class SectorQuestionTest(unittest.TestCase):
    OFFERED = {TEU: Indicator(TEU, "Container", "TEU", "TEU", "", ("MARITIME",), ("VNM",), None)}

    def read(self, *periods, codes=(TEU,), question="?"):
        return sector_question(SectorPlan(codes, periods), self.OFFERED, {"VNM": "Việt Nam", "WLD": "Thế giới"}, question, 2026)

    def test_words_of_the_question_decide_between_a_month_and_months(self):
        self.assertEqual(self.read(AskedPeriod(2026, month=9), question="9 tháng năm 2026?").periods, (AskedPeriod(2026, months=9),))
        self.assertEqual(self.read(AskedPeriod(2026, months=9), question="tháng 9/2026?").periods, (AskedPeriod(2026, month=9),))
        self.assertEqual(self.read(AskedPeriod(2025, months=12)).periods, (AskedPeriod(2025),))

    def test_the_year_before_is_left_to_the_published_growth(self):
        now, before = AskedPeriod(2026, months=11), AskedPeriod(2025, months=11)
        self.assertEqual(self.read(now, before, question="11 tháng 2026 tăng bao nhiêu so với cùng kỳ?").periods, (now,))
        self.assertEqual(self.read(now, before, question="11 tháng 2026 so với cùng kỳ 2025?").periods, (now, before))
        self.assertEqual(self.read(before, question="Năm ngoái so với cùng kỳ?").periods, (before,))

    def test_countries_without_figures_are_left_out(self):
        self.assertEqual(self.read().countries, {"VNM": "Việt Nam"})

    def test_what_the_data_cannot_have_is_refused(self):
        with self.assertRaisesRegex(NotLoaded, "không tự dự báo"):
            self.read(AskedPeriod(2030))
        with self.assertRaisesRegex(NotLoaded, "Đang có: Container"):
            self.read(codes=())
        with self.assertRaises(PlanRejected):
            self.read(codes=("OTHER",))
        for period in (AskedPeriod(2026, month=13), AskedPeriod(2026, quarter=5), AskedPeriod(2026, month=3, quarter=1)):
            with self.assertRaises(PlanRejected):
                self.read(period)
        with self.assertRaisesRegex(PlanRejected, "tách câu hỏi"):
            self.read(*(AskedPeriod(y) for y in range(2020, 2026)))


if __name__ == "__main__":
    unittest.main()
