"""A question from words to a checked answer, with a made-up model and made-up figures."""
import unittest
from datetime import date

from mi.research.application.ports import Routing
from mi.research.domain.claims import Sentence
from mi.research.domain.trade_question import WORLD, PlanRejected, TradePlan, trade_questions
from mi.research.infrastructure.orchestration.question_graph import QuestionGraph
from research.test_answer_from_documents import FakeSpecialist, legal_hit

GOODS, MARKETS = {"COFFEE": "Cà phê"}, {"DEU": "Đức"}
OFFERED = dict([WORLD]) | MARKETS


class FakeGateway:
    """Coffee: 1.200 million USD in 11 months of 2026, 1.500 million in the same months of 2025."""

    def __init__(self, goods=GOODS, markets=MARKETS):
        self.codes = {"commodities": [{"code": c, "name": n} for c, n in goods.items()],
                      "partners": [{"code": c, "name": n} for c, n in markets.items()]}
        self.tools, self.searched = [], []

    def call(self, tool, **args):
        self.tools.append(tool)
        if tool == "find_codes":
            return self.codes
        if tool == "search_documents":
            self.searched.append(args["query"])
            return [legal_hit("p14", "14/2026/TT-BCT", "Điều 5. Hàng hóa có xuất xứ")]
        if tool == "get_evidence":
            return {"citation": f"Hải quan {args['evidence_id']}"}
        year = args["period_from"][:4]
        value = {"2026": 1200 * 10**6, "2025": 1500 * 10**6}[year]
        return {"rows": [{"period_start": f"{year}-01-01", "period_end": f"{year}-11-30", "frequency": "M",
                          "dimensions": {"ytd_months": 11}, "value_usd": value, "net_weight_kg": None,
                          "is_preliminary": False, "evidence_id": year}]}


PLAN = TradePlan("X", ("COFFEE",), ("DEU",), 2026, 2025, 11)


class FakeModel:
    def __init__(self, *drafts, route="numbers", plan=PLAN, about_texts="", about_figures=""):
        self.about_texts, self.about_figures, self.planned = about_texts, about_figures, []
        self.drafts, self.route_reply, self.plan, self.told = list(drafts), route, plan, []

    def route(self, question, today):
        return Routing(self.route_reply, self.about_figures, self.about_texts)

    def plan_trade(self, question, commodities, partners, today):
        self.planned.append(question)
        return self.plan

    def write(self, question, claims, problems):
        self.told.append((claims, problems))
        return self.drafts.pop(0)


GOOD = [Sentence("Xuất khẩu cà phê sang Đức giảm 20,0%, còn 1.200,0 triệu USD.", (1,))]
WRONG = [Sentence("Xuất khẩu cà phê sang Đức tăng 20,0%.", (1,))]


class QuestionGraphTest(unittest.TestCase):
    def ask(self, model, gateway=None, specialist=None, question="câu hỏi"):
        return QuestionGraph(gateway or FakeGateway(), model, specialist, []).answer(question, date(2026, 12, 28))

    def test_a_backed_draft_is_the_answer(self):
        reply = self.ask(FakeModel(GOOD))
        self.assertEqual(reply.lines, [GOOD[0].text])
        self.assertEqual(reply.sources, ["Hải quan 2026", "Hải quan 2025"])

    def test_a_wrong_draft_is_sent_back_with_the_reason(self):
        model = FakeModel(WRONG, GOOD)
        self.assertEqual(self.ask(model).lines, [GOOD[0].text])
        self.assertIn("tăng 20,0%", model.told[1][1][0])

    def test_after_two_wrong_drafts_the_claims_of_the_code_are_shown(self):
        reason = [Sentence("Trị giá giảm 20,0% do giá giảm.", (1,))]
        for bad in (WRONG, reason, [], [Sentence("Giảm 20,0%.", (7,))], [Sentence("Giảm 20,0%.", ())]):
            reply = self.ask(FakeModel(bad, bad))
            self.assertEqual(len(reply.lines), 1)
            self.assertIn("1.200,0 triệu USD, giảm 20,0% so với 1.500,0 triệu USD", reply.lines[0])

    def test_no_data_is_read_for_a_question_out_of_scope(self):
        gateway = FakeGateway()
        reply = self.ask(FakeModel(route="out_of_scope"), gateway)
        self.assertEqual((reply.lines, gateway.tools), ([], []))
        self.assertIn("ngoài phạm vi", reply.notes[0])

    def test_question_the_data_cannot_answer_is_refused(self):
        reply = self.ask(FakeModel(plan=None))
        self.assertEqual(reply.lines, [])
        self.assertIn("chưa có", reply.notes[0])

    def test_no_names_means_all_goods_to_the_world(self):
        model = FakeModel(GOOD, plan=TradePlan("X", ("TOTAL",), ("WLD",), 2026, 2025, None))
        self.ask(model, FakeGateway({}, {}))
        self.assertIn("Trị giá xuất khẩu tất cả hàng hóa 11 tháng đầu năm 2026", model.told[0][0][0])

    def test_refused_sentences_are_kept_with_the_reason(self):
        self.assertIn("tăng 20,0%", self.ask(FakeModel(WRONG, GOOD)).rejected[0])

    def test_question_for_both_gets_the_figures_then_the_rules(self):
        specialist = FakeSpecialist([Sentence("Tra Điều 5 của Thông tư 14/2026/TT-BCT.", (1,))])
        reply = self.ask(FakeModel(GOOD, route="both"), FakeGateway(), specialist)
        self.assertEqual(reply.lines, [GOOD[0].text, "Tra Điều 5 của Thông tư 14/2026/TT-BCT."])
        self.assertEqual(reply.sources, ["Hải quan 2026", "Hải quan 2025", "Hải quan p14"])

    def test_only_the_part_about_rules_is_searched_when_it_keeps_every_name(self):
        question = "Dệt may sang Nhật tăng không, và CPTPP có quy định riêng nào?"
        for proposed, searched in (("Hàng dệt may có quy định riêng nào trong CPTPP?", "Hàng dệt may có quy định riêng nào trong CPTPP?"),
                                   ("Hàng dệt may có quy định riêng nào?", question), ("Quy định dệt may trong RCEP?", question)):
            gateway = FakeGateway()
            self.ask(FakeModel(GOOD, route="both", about_texts=proposed), gateway,
                     FakeSpecialist([Sentence("Tra Điều 5.", (1,))]), question)
            self.assertEqual(gateway.searched, [searched])

    def test_only_the_part_about_figures_is_planned_when_it_keeps_every_number(self):
        question = "Cà phê sang Đức 11 tháng 2026 tăng không, và EVFTA quy định gì?"
        for proposed, planned in (("Cà phê sang Đức 11 tháng 2026 tăng không?",) * 2, ("Cà phê sang Đức tăng không?", question)):
            model = FakeModel(GOOD, route="both", about_figures=proposed)
            self.ask(model, None, FakeSpecialist([Sentence("Tra Điều 5.", (1,))]), question)
            self.assertEqual(model.planned, [planned])

    def test_one_part_that_cannot_be_answered_does_not_stop_the_other(self):
        specialist = FakeSpecialist([Sentence("Tra Điều 5.", (1,))])
        reply = self.ask(FakeModel(route="both", plan=None), FakeGateway(), specialist)
        self.assertEqual(reply.lines, ["Tra Điều 5."])
        self.assertIn("chưa có", reply.notes[0])

    def test_question_about_texts_reads_no_figures(self):
        gateway = FakeGateway()
        self.ask(FakeModel(route="documents"), gateway, FakeSpecialist([Sentence("Tra Điều 5.", (1,))]))
        self.assertNotIn("query_metric", gateway.tools)


class TradeQuestionsTest(unittest.TestCase):
    def questions(self, goods=GOODS, markets=OFFERED, **changes):
        plan = {"flow": "X", "commodities": ("COFFEE",), "partners": ("DEU",), "year": 2026, "against": None,
                "months": None} | changes
        return trade_questions(TradePlan(**plan), goods, markets, 2026)

    def test_whole_country_and_one_market_in_it(self):
        self.assertEqual([q.partner for q in self.questions(partners=("WLD", "DEU"))], ["WLD", "DEU"])

    def test_whole_year_is_the_latest_months_until_the_year_is_over(self):
        self.assertIsNone(self.questions(months=12)[0].months)
        self.assertEqual(self.questions(months=11)[0].months, 11)

    def test_plan_that_does_not_follow_from_the_question_is_refused(self):
        for changes in ({"commodities": ("RICE",)}, {"commodities": ("TOTAL",)}, {"commodities": ()},
                        {"partners": ("WLD",)}, {"partners": ("FRA",)}, {"partners": ()},
                        {"year": 2027}, {"months": 13}, {"against": 2026}):
            with self.assertRaises(PlanRejected, msg=changes):
                self.questions(**changes)

    def test_too_many_pairs_are_refused(self):
        goods = {c: c for c in "ABCD"}
        with self.assertRaisesRegex(PlanRejected, "tối đa 3"):
            self.questions(goods, dict([WORLD]), commodities=tuple(goods), partners=("WLD",))


if __name__ == "__main__":
    unittest.main()
