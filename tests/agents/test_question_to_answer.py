"""A question from words to a checked answer, with a made-up model and made-up figures."""
import time
import unittest
from dataclasses import replace
from datetime import date

from agents.test_answer_from_documents import FakeSpecialist, legal_hit
from agents.test_compare_trade import row
from mi.agents.evidence.domain.claims import Draft, Sentence
from mi.agents.figures.application.figures_agent import figures_agent
from mi.agents.figures.domain.trade_question import (
    WORLD,
    PlanRejected,
    TradePlan,
    trade_questions,
    with_flows_of,
    with_owners_of,
    with_period_of,
)
from mi.agents.intake.infrastructure.question_reader import AGENTS
from mi.agents.official_web.application.answer_from_web import web_search
from mi.agents.origin_rules.application.answer_from_documents import origin_rules_agent
from mi.harness.application.agent import Handover
from mi.harness.application.ports import ModelUnavailable, OutOfTime
from mi.harness.application.reply import as_text
from mi.harness.domain.follow_up import Turn
from mi.harness.infrastructure.orchestration.question_graph import QuestionGraph
from mi.harness.infrastructure.orchestration.step_log import LoggedTools

GOODS, MARKETS = {"COFFEE": "Cà phê"}, {"DEU": "Đức"}
OFFERED = dict([WORLD]) | MARKETS


WEB_PAGE = {"evidence_id": "w1", "title": "Tin xuất khẩu", "url": "https://moit.gov.vn/a", "domain": "moit.gov.vn",
            "text": "Đồng Nai xuất khẩu 23,5 tỷ USD năm 2024."}


class FakeGateway:
    """Coffee: 1.200 million USD in 11 months of 2026, 1.500 million in the same months of 2025."""

    def __init__(self, goods=GOODS, markets=MARKETS):
        self.codes = {"commodities": [{"code": c, "name": n, "matched": n.lower()} for c, n in goods.items()],
                      "partners": [{"code": c, "name": n, "matched": n} for c, n in markets.items()]}
        self.tools, self.searched, self.pages = [], [], [WEB_PAGE]
        self.read, self.whole_pages = [], []

    def call(self, tool, **args):
        self.tools.append(tool)
        if tool == "find_codes":
            return self.codes
        if tool == "search_web":
            self.searched.append(args["query"])
            return self.pages
        if tool == "read_web_page":
            self.read.append(args["url"])
            return self.whole_pages
        if tool == "search_documents":
            self.searched.append(args["query"])
            return [legal_hit("p14", "14/2026/TT-BCT", "Điều 5. Hàng hóa có xuất xứ")]
        if tool == "get_evidence":
            return {"citation": f"Hải quan {args['evidence_id']}"}
        year = args["period_from"][:4]
        value = {"2026": 1200 * 10**6, "2025": 1500 * 10**6}[year]
        return {"rows": [row(int(year), 11, value) | {"evidence_id": year}]}


PLAN = TradePlan("X", ("COFFEE",), ("DEU",), 2026, 2025, 11)
NO_FIGURES = replace(PLAN, missing="province")


class FakeModel:
    out_of_scope = "Câu hỏi nằm ngoài phạm vi"

    def __init__(self, *drafts, route="numbers", plan=PLAN, about_texts="", about_figures="", restated=None, labels=None,
                 sector_plan=NO_FIGURES):
        self.labels, self.sector_plan, self.offered = labels or {}, sector_plan, None
        self.restated = restated
        self.about_texts, self.about_figures, self.planned = about_texts, about_figures, []
        self.drafts, self.route_reply, self.plan, self.told = list(drafts), route, plan, []

    def restate(self, question, earlier, notes):
        return self.restated or question

    def route(self, question, today):
        parts = {"figures": Handover(self.about_figures, self.labels), "origin_rules": Handover(self.about_texts)}
        return {agent: parts[agent] for agent in AGENTS[self.route_reply]}

    def plan_trade(self, question, commodities, partners, today):
        self.planned.append(question)
        return self.plan

    def plan_sectors(self, question, indicators, today):
        self.planned.append(question)
        self.offered = indicators
        return self.sector_plan

    def write(self, question, claims, problems):
        self.told.append((claims, problems))
        return self.drafts.pop(0)


GOOD = [Sentence("Xuất khẩu cà phê sang Đức giảm 20,0%, còn 1.200,0 triệu USD.", (1,))]
WRONG = [Sentence("Xuất khẩu cà phê sang Đức tăng 20,0%.", (1,))]


def question_graph(gateway, model, specialist=None, web_writer=None):
    tools = LoggedTools(gateway)
    return QuestionGraph(model, {"figures": figures_agent(tools, model), "origin_rules": origin_rules_agent(tools, specialist)},
                         web_writer and web_search(tools, web_writer), [])


class GraphTest(unittest.TestCase):
    def ask(self, model, gateway=None, specialist=None, question="câu hỏi", web=False):
        graph = question_graph(gateway or FakeGateway(), model, specialist, specialist if web else None)
        return graph.answer(question, date(2026, 12, 28))


class QuestionGraphTest(GraphTest):
    def test_a_backed_draft_is_the_answer(self):
        reply = self.ask(FakeModel(GOOD))
        self.assertEqual(reply.lines, [GOOD[0].text])
        self.assertEqual(reply.sources, ["Hải quan 2026", "Hải quan 2025"])

    def test_a_wrong_draft_is_sent_back_with_the_reason(self):
        model = FakeModel(WRONG, GOOD)
        self.assertEqual(self.ask(model).lines, [GOOD[0].text])
        self.assertIn("tăng 20,0%", model.told[1][1][0])

    def test_an_answer_without_any_amount_is_sent_back(self):
        model = FakeModel([Sentence("11 tháng đầu năm 2026, xuất khẩu cà phê sang Đức giảm.", (1,))], GOOD)
        self.assertEqual(self.ask(model).lines, [GOOD[0].text])

    def test_after_two_wrong_drafts_the_claims_of_the_code_are_shown(self):
        reason = [Sentence("Trị giá giảm 20,0% do giá giảm.", (1,))]
        for bad in (WRONG, reason, [], [Sentence("Giảm 20,0%.", (7,))], [Sentence("Giảm 20,0%.", ())]):
            reply = self.ask(FakeModel(bad, bad))
            self.assertEqual(len(reply.lines), 1)
            self.assertIn("1.200,0 triệu USD, giảm 20,0% so với 1.500,0 triệu USD", reply.lines[0])

    def test_a_list_is_shown_as_code_wrote_it(self):
        model = FakeModel(plan=TradePlan("X", ("COFFEE",), ("DEU",), 2026, months=11, rank="goods"))
        class Rows(FakeGateway):
            def call(self, tool, **args):
                if tool != "query_metric":
                    return super().call(tool, **args)
                return {"rows": [row(2026, 11, 2 * 10**9, commodity="TOTAL", partner="DEU"),
                                 row(2026, 11, 10**9, partner="DEU")]}
        reply = self.ask(model, Rows())
        self.assertEqual((len(reply.lines), model.told), (2, []))
        self.assertIn("chiếm 50,0%", as_text(reply.lines))

    def test_no_data_is_read_for_a_question_out_of_scope(self):
        gateway = FakeGateway()
        reply = self.ask(FakeModel(route="out_of_scope"), gateway)
        self.assertEqual((reply.lines, gateway.tools), ([], []))
        self.assertIn("ngoài phạm vi", reply.notes[0])

    def test_question_the_data_cannot_answer_is_refused(self):
        reply = self.ask(FakeModel(plan=NO_FIGURES))
        self.assertEqual(reply.lines, [])
        self.assertIn("chưa có", reply.notes[0])

    def test_a_reason_the_question_does_not_give_is_no_reason(self):
        for missing in ("forecast", "quarter", "half_month"):
            model = FakeModel(GOOD, plan=replace(PLAN, missing=missing))
            self.assertEqual(self.ask(model, question="Xuất khẩu cà phê sang Đức cả năm 2026?").lines, [GOOD[0].text], missing)
        for question, missing in (("Dự báo xuất khẩu cà phê năm 2026?", "forecast"), ("Xuất khẩu quý 3/2026?", "quarter"),
                                  ("Xuất khẩu kỳ 1 tháng 3/2026 (1 đến 15/3)?", "half_month"), ("?", "other")):
            reply = self.ask(FakeModel(plan=replace(PLAN, missing=missing)), question=question)
            self.assertEqual((reply.lines, reply.not_loaded), ([], True), question)
        reply = self.ask(FakeModel(plan=replace(PLAN, missing="forecast", year=2028)), question="Xuất khẩu năm 2028?")
        self.assertIn("chưa có dự báo", reply.notes[0])

    def test_a_plain_question_is_not_refused_because_the_model_sees_a_gap(self):
        answer = Sentence("Xuất khẩu cà phê sang Đức 11 tháng đầu năm 2026 đạt 1.200,0 triệu USD.", (1,))
        for missing in ("other", "not_listed"):
            model = FakeModel([answer], plan=replace(NO_FIGURES, missing=missing, commodities=()))
            reply = self.ask(model, question="Xuất khẩu cà phê sang Đức 11 tháng năm 2026 là bao nhiêu?")
            self.assertEqual(reply.lines, [answer.text], missing)

    def test_a_draft_that_says_figures_are_missing_is_sent_back(self):
        model = FakeModel([GOOD[0], Sentence("Dữ liệu không cung cấp mức tăng của khu vực FDI.", (1,))], GOOD)
        self.assertEqual(self.ask(model).lines, [GOOD[0].text])
        self.assertIn("thiếu số liệu", model.told[1][1][0])

    def test_no_names_means_all_goods_to_the_world(self):
        model = FakeModel(GOOD, plan=TradePlan("X", ("TOTAL",), ("WLD",), 2026, 2025, None))
        self.ask(model, FakeGateway({}, {}))
        self.assertIn("Trị giá xuất khẩu tất cả hàng hóa 11 tháng đầu năm 2026", model.told[0][0][0])

    def test_refused_sentences_are_kept_with_the_reason(self):
        self.assertIn("tăng 20,0%", self.ask(FakeModel(WRONG, GOOD)).rejected[0])

    def test_question_for_both_gets_the_figures_then_the_rules(self):
        specialist = FakeSpecialist([Sentence("Tra Điều 5 của Thông tư 14/2026/TT-BCT.", (1,))])
        reply = self.ask(FakeModel(GOOD, route="numbers_and_documents"), FakeGateway(), specialist)
        self.assertEqual(reply.lines, [GOOD[0].text, "Tra Điều 5 của Thông tư 14/2026/TT-BCT."])
        self.assertEqual(reply.sources, ["Hải quan 2026", "Hải quan 2025", "Hải quan p14"])

    def test_only_the_part_about_rules_is_searched_when_it_keeps_every_name(self):
        question = "Dệt may sang Nhật tăng không, và CPTPP có quy định riêng nào?"
        for proposed, searched in (("Hàng dệt may có quy định riêng nào trong CPTPP?", "Hàng dệt may có quy định riêng nào trong CPTPP?"),
                                   ("Hàng dệt may có quy định riêng nào?", question), ("Quy định dệt may trong RCEP?", question)):
            gateway = FakeGateway()
            self.ask(FakeModel(GOOD, route="numbers_and_documents", about_texts=proposed), gateway,
                     FakeSpecialist([Sentence("Tra Điều 5.", (1,))]), question)
            self.assertEqual(gateway.searched, [searched])

    def test_only_the_part_about_figures_is_planned_when_it_keeps_every_number(self):
        question = "Cà phê sang Đức 11 tháng 2026 tăng không, và EVFTA quy định gì?"
        for proposed, planned in (("Cà phê sang Đức 11 tháng 2026 tăng không?",) * 2, ("Cà phê sang Đức tăng không?", question)):
            model = FakeModel(GOOD, route="numbers_and_documents", about_figures=proposed)
            self.ask(model, None, FakeSpecialist([Sentence("Tra Điều 5.", (1,))]), question)
            self.assertEqual(model.planned, [planned])

    def test_one_part_that_cannot_be_answered_does_not_stop_the_other(self):
        specialist = FakeSpecialist([Sentence("Tra Điều 5.", (1,))])
        reply = self.ask(FakeModel(route="numbers_and_documents", plan=NO_FIGURES), FakeGateway(), specialist)
        self.assertEqual(reply.lines, ["Tra Điều 5."])
        self.assertIn("chưa có", reply.notes[0])

    def test_question_about_texts_reads_no_figures(self):
        gateway = FakeGateway()
        self.ask(FakeModel(route="documents"), gateway, FakeSpecialist([Sentence("Tra Điều 5.", (1,))]))
        self.assertNotIn("query_metric", gateway.tools)


class ConversationTest(GraphTest):
    EARLIER = [Turn("Xuất khẩu cà phê 11 tháng năm 2026 là bao nhiêu?", "7.551,5 triệu USD.")]

    def graph(self, model, specialist=None, gateway=None):
        return question_graph(gateway or FakeGateway(), model, specialist)

    def test_follow_up_is_read_with_the_turns_before_it(self):
        model = FakeModel(GOOD, restated="Xuất khẩu cà phê sang Đức 11 tháng năm 2026?")
        reply = self.graph(model).answer("còn sang Đức?", date(2026, 12, 28), self.EARLIER)
        self.assertEqual((reply.understood, model.planned), (model.restated, [model.restated]))

    def test_restated_question_with_a_number_nobody_said_is_not_used(self):
        for restated in ("Xuất khẩu cà phê sang Đức 11 tháng năm 2024?", ""):
            model = FakeModel(GOOD, restated=restated)
            self.assertEqual(self.graph(model).answer("còn sang Đức?", date(2026, 12, 28), self.EARLIER).understood, "còn sang Đức?")

    def test_first_question_is_taken_as_it_is(self):
        self.assertIsNone(self.graph(FakeModel(GOOD, restated="khác")).answer("câu hỏi", date(2026, 12, 28)).understood)

    def test_figures_are_shown_when_the_texts_take_too_long(self):
        class Slow(FakeSpecialist):
            def search_more(self, *args, **options):
                time.sleep(1.5)
        graph = self.graph(FakeModel(GOOD, route="numbers_and_documents"), Slow())
        reply = graph.answer("câu hỏi", date(2026, 12, 28), limit_s=0.8)
        self.assertEqual(reply.lines, [GOOD[0].text])
        self.assertIn("chưa trả lời xong", reply.notes[0])

    def test_nothing_ready_in_time_is_an_error(self):
        class Slow(FakeModel):
            def route(self, question, today):
                time.sleep(0.5)
        with self.assertRaises(OutOfTime):
            self.graph(Slow()).answer("câu hỏi", date(2026, 12, 28), limit_s=0.1)

    def test_figures_are_shown_when_the_other_specialist_fails(self):
        class Broken(FakeSpecialist):
            def search_more(self, *args, **options):
                time.sleep(0.3)
                raise ModelUnavailable("model x không trả lời")
        reply = self.graph(FakeModel(GOOD, route="numbers_and_documents"), Broken()).answer("câu hỏi", date(2026, 12, 28))
        self.assertEqual(reply.lines, [GOOD[0].text])
        self.assertIn("model x không trả lời", reply.notes[0])

    def test_steps_tools_and_evidence_are_noted(self):
        graph = self.graph(FakeModel(GOOD))
        reply = graph.answer("câu hỏi", date(2026, 12, 28))
        self.assertEqual([s.name for s in graph.steps], ["route", "plan", "read", "write", "check"])
        self.assertEqual([t.tool for t in graph.steps[2].tools], ["query_metric"] * 2 + ["get_evidence"] * 2)
        self.assertEqual(reply.evidence, {GOOD[0].text: ("2026", "2025")})


class WebTest(GraphTest):
    FROM_WEB = Sentence("Đồng Nai xuất khẩu 23,5 tỷ USD năm 2024.", (1,))

    def ask_web(self, model, *drafts, gateway=None, question="Xuất khẩu của Đồng Nai năm 2024?"):
        self.gateway = gateway or FakeGateway()
        return self.ask(model, self.gateway, FakeSpecialist(web=drafts), question, web=True)

    def test_figures_that_are_not_loaded_are_looked_for_on_the_web_and_kept_apart(self):
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), [self.FROM_WEB])
        self.assertEqual((reply.lines, reply.from_web), ([], [self.FROM_WEB.text]))
        self.assertIn("chưa có", reply.notes[0])                       # says first that the data has no answer
        self.assertEqual(reply.sources, ["Hải quan w1"])

    def test_loaded_figures_keep_the_web_out(self):
        reply = self.ask_web(FakeModel(GOOD))
        self.assertEqual((reply.lines, self.gateway.searched), ([GOOD[0].text], []))

    def test_unclear_or_foreign_questions_keep_the_web_out(self):
        for model in (FakeModel(route="out_of_scope"), FakeModel(plan=TradePlan("X", ("RICE",), ("DEU",), 2026, None, None))):
            self.ask_web(model)
            self.assertEqual(self.gateway.searched, [])

    def test_number_that_is_not_in_the_excerpt_is_refused(self):
        for text in ("Đồng Nai xuất khẩu 25,3 tỷ USD.", "Đồng Nai xuất khẩu 23,5 triệu USD năm 2024."):
            wrong = [Sentence(text, (1,))]
            reply = self.ask_web(FakeModel(plan=NO_FIGURES), wrong, wrong)
            self.assertEqual((reply.from_web, reply.sources), ([], []))
        self.assertIn("không thấy câu trả lời", reply.notes[-1])

    def test_number_that_the_excerpt_gives_to_another_name_is_refused(self):
        gateway = FakeGateway()
        gateway.pages = [WEB_PAGE | {"text": "Cà phê Robusta đạt 32,0 nghìn tấn; cà phê Arabica đạt 8,4 nghìn tấn."}]
        wrong, right = [Sentence("Cà phê Robusta đạt 8,4 nghìn tấn.", (1,))], [Sentence("Cà phê Arabica đạt 8,4 nghìn tấn.", (1,))]
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), wrong, right, gateway=gateway)
        self.assertEqual(reply.from_web, [right[0].text])
        self.assertIn("đoạn ghi cho cà phê Arabica", reply.rejected[0])

    def test_share_written_as_growth_is_refused(self):
        gateway = FakeGateway()
        gateway.pages = [WEB_PAGE | {"text": "EU chiếm 40,8% kim ngạch cà phê."}]
        wrong, right = [Sentence("Cà phê sang EU tăng 40,8%.", (1,))], [Sentence("EU chiếm 40,8% kim ngạch cà phê.", (1,))]
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), wrong, right, gateway=gateway)
        self.assertEqual(reply.from_web, [right[0].text])
        self.assertIn("tỷ trọng, không phải mức tăng", reply.rejected[0])

    def test_what_the_pages_leave_open_is_said(self):
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), Draft((self.FROM_WEB,), "phần của khu vực FDI"))
        self.assertEqual((reply.from_web, reply.notes[-1]), ([self.FROM_WEB.text], "Chưa trả lời được: phần của khu vực FDI."))

    def test_the_page_itself_is_read_when_its_excerpt_does_not_answer(self):
        gateway = FakeGateway()
        gateway.pages = [WEB_PAGE | {"text": "Đồng Nai công bố số liệu.", "url": f"https://moit.gov.vn/{n}"} for n in "abc"]
        gateway.whole_pages = [WEB_PAGE | {"evidence_id": "w2"}]
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), [], [self.FROM_WEB], gateway=gateway)
        self.assertEqual((reply.from_web, reply.sources), ([self.FROM_WEB.text], ["Hải quan w2"]))
        self.assertEqual(gateway.read, ["https://moit.gov.vn/a", "https://moit.gov.vn/b"])

    def test_year_of_the_question_is_not_proof_of_the_year_of_the_page(self):
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), *[[Sentence("Năm 2025 Đồng Nai xuất khẩu 23,5 tỷ USD.", (1,))]] * 2,
                             question="Xuất khẩu của Đồng Nai năm 2025?")
        self.assertEqual(reply.from_web, [])

    def test_search_that_is_refused_is_said(self):
        class Refused(FakeGateway):
            def call(self, tool, **args):
                if tool == "search_web":
                    raise RuntimeError("đã dùng hết 40 lượt tìm web hôm nay")
                return super().call(tool, **args)
        reply = self.ask_web(FakeModel(plan=NO_FIGURES), gateway=Refused())
        self.assertIn("đã dùng hết 40 lượt", reply.notes[-1])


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

    def test_list_of_markets_takes_the_whole_and_one_number_of_lines(self):
        asked = {"goods": GOODS, "markets": dict([WORLD]), "partners": ("WLD",), "rank": "markets"}
        largest, = self.questions(**asked)
        self.assertEqual((largest.whole.partner, largest.top, largest.whole.against), ("WLD", 5, None))
        fallen, = self.questions(**asked, order="fall")
        self.assertEqual((fallen.top, fallen.whole.against), (15, 2025))

    def test_list_of_goods_comes_with_the_owners_of_the_whole(self):
        ranking, whole = self.questions(partners=("DEU",), rank="goods", owners=("fdi",))
        self.assertEqual((ranking.whole.commodity, ranking.whole.partner), ("TOTAL", "DEU"))
        self.assertEqual(whole.owners, ("fdi",))

    def test_month_and_first_months_can_be_asked_together(self):
        self.assertEqual([(q.months, q.month) for q in self.questions(months=2, month=2)], [(None, 2), (2, None)])

    def test_words_of_the_question_decide_between_a_month_and_months(self):
        for question, months, month in (("3 tháng đầu năm 2026", 3, None), ("tháng 3/2026", None, 3),
                                        ("trong tháng 03 năm 2026", None, 3), ("đến hết tháng 3 năm 2026", 3, None)):
            for read in ({"months": 3}, {"month": 3}):
                got = with_period_of(TradePlan("X", (), (), 2026, **read), question)
                self.assertEqual((got.months, got.month), (months, month), question)
        both = TradePlan("X", (), (), 2026, months=3, month=3)
        self.assertEqual(with_period_of(both, "tháng 3 và 3 tháng đầu năm"), both)

    def test_owners_named_in_the_question_are_not_left_out(self):
        for question, owners in (("5 nhóm hàng lớn nhất và tỷ trọng khu vực FDI?", ("fdi",)), ("giá gạo trong nước", ()),
                                 ("khu vực FDI và khu vực trong nước tăng bao nhiêu?", ("fdi", "domestic"))):
            self.assertEqual(with_owners_of(TradePlan("X", (), (), 2026), question).owners, owners)
        self.assertEqual(with_owners_of(TradePlan("X", (), (), 2026, owners=("fdi",)), "FDI?").owners, ("fdi",))

    def test_both_flows_are_read_when_the_question_names_both(self):
        for question, flow in (("Trị giá xuất khẩu, nhập khẩu 11 tháng 2026?", "XM"), ("Xuất nhập khẩu với Đức?", "XM"),
                               ("Cán cân thương mại năm 2026?", "XM"), ("Việt Nam xuất siêu sang Đức bao nhiêu?", "XM"),
                               ("Xuất khẩu cà phê sang Đức?", "X"), ("5 thị trường nhập khẩu cà phê của Việt Nam?", "X")):
            self.assertEqual(with_flows_of(TradePlan("X", (), (), 2026), question).flow, flow, question)
        self.assertEqual(with_flows_of(TradePlan("M", (), (), 2026, rank="goods"), "Nhóm hàng xuất nhập khẩu lớn nhất?").flow, "M")
        self.assertEqual([q.flow for q in self.questions(flow="XM")], ["X", "M"])

    def test_what_is_left_over_is_not_compared_between_years(self):
        with self.assertRaisesRegex(PlanRejected, "đổi cách chia nhóm"):
            self.questions({"OTHER_GOODS": "Hàng hóa khác"}, commodities=("OTHER_GOODS",), against=2025)

    def test_too_many_pairs_are_refused(self):
        goods = {c: c for c in "ABCD"}
        with self.assertRaisesRegex(PlanRejected, "tối đa 3"):
            self.questions(goods, dict([WORLD]), commodities=tuple(goods), partners=("WLD",))


if __name__ == "__main__":
    unittest.main()
