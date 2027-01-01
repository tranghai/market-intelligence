"""Statements about legal texts, with a made-up model. The passages are invented."""
import unittest
from datetime import date

from mi.agents.evidence.domain.claims import Draft, Sentence
from mi.agents.origin_rules.application.answer_from_documents import answer_from_documents
from mi.harness.application.agent import Task

TODAY = date(2026, 12, 28)


def legal_hit(evidence_id, number, text, status="in_force", **changes):
    return {"evidence_id": evidence_id, "doc_number": number, "title": "van_ban.pdf",
            "legal_title": "Quy tắc xuất xứ EVFTA", "section": "Chương II",
            "text": text, "legal_status": status, "effective_from": "2026-05-10", "in_force_until": None,
            "repealed_by": None, "amended_by": None} | changes


NEW = legal_hit("p14", "14/2026/TT-BCT", "Điều 26. C/O có hiệu lực 12 tháng. Lô hàng không quá 6.000 EUR được tự khai báo.")
OLD = legal_hit("p11", "11/2020/TT-BCT", "Điều 5. Quy định cũ.", "expired", effective_from="2020-08-01",
                in_force_until="2026-05-10", repealed_by=["14/2026/TT-BCT"])
GOOD = Sentence("C/O có hiệu lực 12 tháng theo Điều 26 của Thông tư 14/2026/TT-BCT.", (1,))


class FakeGateway:
    def __init__(self, *searches):
        self.searches, self.asked = list(searches), []

    def call(self, tool, **args):
        if tool == "get_evidence":
            return {"citation": f"Bộ Công Thương {args['evidence_id']}"}
        if tool == "find_codes":
            return {"commodities": [], "partners": [{"code": "JPN"}] if "Nhật Bản" in args["text"] else []}
        self.asked.append(args)
        return self.searches.pop(0) if self.searches else []


class FakeSpecialist:
    """A draft is a list of sentences, or a Draft when it also says what is missing."""

    def __init__(self, *drafts, more=(), after_no_answer=(), web=()):
        self.web = list(web)
        self.drafts, self.more, self.after_no_answer, self.told = list(drafts), more, after_no_answer, []

    def search_more(self, question, today, found, search, *, not_enough=False):
        for query in self.after_no_answer if not_enough else self.more:
            search(*query)

    def write(self, question, passages, problems):
        self.told.append((passages, list(problems)))
        return _as_draft(self.drafts.pop(0))

    def write_from_web(self, question, pages, problems):
        return _as_draft(self.web.pop(0))


def _as_draft(written):
    return written if isinstance(written, Draft) else Draft(tuple(written))


class AnswerFromDocumentsTest(unittest.TestCase):
    def answer(self, specialist, *searches, question="Quy tắc EVFTA thế nào?"):
        self.gateway = FakeGateway(*searches)
        return answer_from_documents(self.gateway, specialist, Task(question, question, TODAY))

    def test_statement_found_in_its_passage_is_shown_with_status_and_source(self):
        reply = self.answer(FakeSpecialist([GOOD]), [NEW])
        self.assertEqual((reply.lines, reply.sources), ([GOOD.text], ["Bộ Công Thương p14"]))
        self.assertEqual(reply.notes, ["14/2026/TT-BCT có hiệu lực từ 10/05/2026"])

    def test_details_that_are_not_in_the_passage_are_refused(self):
        for text in ("C/O có hiệu lực 10 tháng.", "Theo Điều 27, C/O có hiệu lực 12 tháng.",
                     "Theo Thông tư 41/2022/TT-BCT, C/O có hiệu lực 12 tháng.", "Xem Phụ lục II.", "Hạn mức là 60.000 EUR.",
                     "C/O có hiệu lực từ 11/05/2026.", "Tối đa 12%."):
            model = FakeSpecialist([Sentence(text, (1,)), GOOD], [Sentence(text, (1,)), GOOD])
            reply = self.answer(model, [NEW])
            self.assertEqual(reply.lines, [GOOD.text], text)      # only the wrong sentence is left out
            self.assertIn(text, model.told[1][1][0])

    def test_sentence_about_an_agreement_must_name_a_passage_about_it(self):
        draft = [Sentence("CPTPP cũng quy định 12 tháng.", (1,))]
        reply = self.answer(FakeSpecialist(draft, draft), [NEW])
        self.assertEqual(reply.lines, [])
        self.assertIn("CPTPP", reply.rejected[0])

    def test_a_denial_needs_a_passage_that_makes_it(self):
        draft = [Sentence("EVFTA không có cơ chế tự chứng nhận.", (1,))]
        other = [Sentence("EVFTA không có tự chứng nhận xuất xứ.", (1,))]
        self.assertEqual(self.answer(FakeSpecialist(other, other), [NEW]).lines, [])
        third = [Sentence("EVFTA không có chế độ tự chứng nhận xuất xứ.", (1,))]
        self.assertEqual(self.answer(FakeSpecialist(third, third), [NEW]).lines, [])
        self.assertEqual(self.answer(FakeSpecialist(draft, draft), [NEW]).lines, [])
        says_so = legal_hit("p2", "14/2026/TT-BCT", "Không có cơ chế tự chứng nhận cho lô hàng này.")
        self.assertEqual(self.answer(FakeSpecialist(draft), [says_so]).lines, [draft[0].text])

    def test_annex_in_a_file_of_its_own_is_named_to_the_model(self):
        rule = legal_hit("p7", "03/2019/TT-BCT", "Chương 61. CC.", title="CPTPP PhuLuc7 DetMay 03-2019 TT-BCT")
        model = FakeSpecialist([Sentence("Tra Phụ lục VII của Thông tư 03/2019/TT-BCT.", (1,))])
        self.assertEqual(len(self.answer(model, [rule]).lines), 1)
        self.assertIn("Phụ lục VII", model.told[0][0])

    def test_points_and_split_annexes_can_be_cited_the_usual_way(self):
        text = "Điều 4. Các phụ lục\nc) Phụ lục IIIa: Nguyên liệu.\nd) Phụ lục IIIb: Sản phẩm."
        good = [Sentence("Phụ lục III (IIIa, IIIb) nêu ở điểm c Điều 4.", (1,))]
        self.assertEqual(len(self.answer(FakeSpecialist(good), [legal_hit("p1", "14/2026/TT-BCT", text)]).lines), 1)
        bad = [Sentence("Xem điểm g Điều 4.", (1,))]
        self.assertEqual(self.answer(FakeSpecialist(bad, bad), [legal_hit("p1", "14/2026/TT-BCT", text)]).lines, [])

    def test_markets_come_from_the_whole_question_even_when_the_part_leaves_them_out(self):
        gateway = FakeGateway([NEW])
        answer_from_documents(gateway, FakeSpecialist([GOOD]), Task(
            "Dệt may sang Nhật Bản tăng không, EVFTA quy định gì?", "EVFTA quy định gì?", TODAY))
        self.assertEqual((gateway.asked[0]["query"], gateway.asked[0]["markets"]), ("EVFTA quy định gì?", ["JPN"]))

    def test_the_same_detail_in_another_form_is_accepted(self):
        hit = legal_hit("p1", "14/2026/TT-BCT", "Có hiệu lực từ ngày 10 tháng 5 năm 2026. Điều 19, khoản 2: trị giá 6.000 EUR.")
        for text in ("Có hiệu lực từ 10/5/2026.", "Hạn mức 6000 EUR theo khoản 2 Điều 19.", "Xem Thông tư 14/2026."):
            draft = [Sentence(text, (1,))]
            self.assertEqual(self.answer(FakeSpecialist(draft), [hit]).lines, [text])

    def test_sentence_must_name_a_passage_that_was_found(self):
        for passages in ((), (2,), (0,)):
            bad = [Sentence("C/O có hiệu lực 12 tháng.", passages)]
            self.assertEqual(self.answer(FakeSpecialist(bad, bad), [NEW]).lines, [])

    def test_expired_text_in_the_question_is_looked_up_and_its_successor_named(self):
        text = "Không. Thông tư 11/2020/TT-BCT hết hiệu lực từ 10/05/2026 và được thay bằng 14/2026/TT-BCT."
        reply = self.answer(FakeSpecialist([Sentence(text, (2,))]), [NEW, OLD],
                            question="Có thể chỉ dựa vào Thông tư 11/2020 không?")
        self.assertEqual(reply.lines, [text])
        self.assertEqual(reply.notes, ["11/2020/TT-BCT đã hết hiệu lực từ 10/05/2026; thay bằng 14/2026/TT-BCT"])
        self.assertIn("11/2020/TT-BCT", self.gateway.asked[0]["query"])
        self.assertTrue(self.gateway.asked[0]["include_expired"])

    def test_status_of_the_text_asked_about_is_shown_even_when_the_model_leaves_it_out(self):
        reply = self.answer(FakeSpecialist([GOOD]), [NEW, OLD], question="Có thể chỉ dựa vào Thông tư 11/2020 không?")
        self.assertIn("11/2020/TT-BCT đã hết hiệu lực", reply.notes[0])
        self.assertIn("14/2026/TT-BCT có hiệu lực", reply.notes[1])

    def test_passages_of_a_second_search_go_on_counting(self):
        model = FakeSpecialist([Sentence("Điều 5 là quy định cũ.", (2,))], more=[("quy định cũ", "EVFTA", date(2026, 3, 1))])
        reply = self.answer(model, [NEW], [NEW, OLD])
        self.assertEqual(reply.sources, ["Bộ Công Thương p11"])
        self.assertEqual(self.gateway.asked[1]["as_of"], "2026-03-01")

    def test_agreement_without_a_text_is_refused_before_a_model_is_asked(self):
        reply = self.answer(FakeSpecialist(), [NEW], question="Quy tắc xuất xứ VIFTA thế nào?")
        self.assertEqual((reply.lines, reply.notes), ([], ["Hệ thống chưa có văn bản về VIFTA."]))

    def test_passages_that_do_not_answer_lead_to_one_more_search(self):
        model = FakeSpecialist([], [Sentence("Điều 5 là quy định cũ.", (2,))], after_no_answer=[("quy định khác",)])
        self.assertEqual(self.answer(model, [NEW], [NEW, OLD]).lines, ["Điều 5 là quy định cũ."])

    def test_annex_replaced_by_another_text_is_named_to_the_reader(self):
        old = legal_hit("p3", "03/2019/TT-BCT", "Phụ lục IV: Mẫu C/O.", legal_title="Quy tắc xuất xứ CPTPP",
                        amended_by=["06/2020/TT-BCT (2020-05-08)"])
        new = legal_hit("p6", "06/2020/TT-BCT", "4. Bãi bỏ Phụ lục IV (Mẫu C/O) ban hành kèm theo Thông tư số 03/2019/TT-BCT "
                        "và thay thế bằng Phụ lục II ban hành kèm theo Thông tư này.", legal_title="Sửa đổi CPTPP")
        note = "Phụ lục IV của 03/2019/TT-BCT đã được thay bằng Phụ lục II của 06/2020/TT-BCT"
        for text, told in (("Mẫu ở Phụ lục IV của Thông tư 03/2019/TT-BCT.", True), ("Theo Thông tư 03/2019/TT-BCT.", False),
                           ("Phụ lục IV của 03/2019/TT-BCT đã bị 06/2020/TT-BCT thay.", False)):
            reply = self.answer(FakeSpecialist([Sentence(text, (1, 2))]), [old], [new], question="CPTPP quy định gì?")
            self.assertEqual((reply.lines, note in reply.notes), ([text], told))
        self.assertEqual(self.gateway.asked[1]["agreement"], "CPTPP")

    def test_question_about_a_whole_text_is_searched_chapter_by_chapter(self):
        self.answer(FakeSpecialist([GOOD]), [NEW], question="Thông tư 14/2026/TT-BCT quy định những nội dung chính nào?")
        self.assertIn(("Cộng gộp", "14/2026/TT-BCT"), [(a["query"], a.get("document")) for a in self.gateway.asked])

    def test_question_about_proof_of_origin_also_looks_for_the_name_of_the_form(self):
        self.answer(FakeSpecialist([GOOD]), [NEW], question="C/O EVFTA có hiệu lực bao lâu?")
        self.assertEqual([a["agreement"] for a in self.gateway.asked[1:]], ["EVFTA", "EVFTA"])
        self.assertIn("Mẫu C/O", self.gateway.asked[2]["query"])

    def test_not_more_than_is_not_less_than(self):
        for text, shown in (("Lô hàng dưới 6.000 EUR.", False), ("Lô hàng không quá 6.000 EUR.", True)):
            draft = [Sentence(text, (1,))]
            self.assertEqual(bool(self.answer(FakeSpecialist(draft, draft), [NEW]).lines), shown)

    def test_a_question_about_four_agreements_gets_two_passages_for_each(self):
        self.answer(FakeSpecialist([GOOD]), [NEW], question="So sánh C/O của EVFTA, CPTPP, RCEP và UKVFTA?")
        self.assertEqual(self.gateway.asked[0]["k"], 8)

    def test_what_the_passages_leave_open_makes_the_answer_partial(self):
        reply = self.answer(FakeSpecialist(Draft((GOOD,), "tiêu chí riêng cho cà phê")), [NEW])
        self.assertEqual((reply.lines, reply.partial), ([GOOD.text], True))
        self.assertEqual(reply.notes[0], "Chưa trả lời được: tiêu chí riêng cho cà phê.")
        self.assertFalse(self.answer(FakeSpecialist([GOOD]), [NEW]).partial)

    def test_a_remark_that_the_data_lacks_something_is_no_answer(self):
        """Section 5 of the coffee brief of 1 January 2027 was counted as answered by such a sentence."""
        remark = Sentence("Tiêu chí cho mã HS 0901 không có trong các dữ liệu hiện có.", (1,))
        reply = self.answer(FakeSpecialist([GOOD, remark]), [NEW])
        self.assertEqual((reply.lines, reply.partial, reply.notes[0]),
                         ([GOOD.text], True, "Nguồn tìm được chỉ trả lời một phần câu hỏi."))
        alone = self.answer(FakeSpecialist([remark]), [NEW])
        self.assertEqual((alone.lines, alone.not_loaded), ([], True))

    def test_details_the_model_adds_to_what_is_missing_are_not_shown(self):
        reply = self.answer(FakeSpecialist(Draft((GOOD,), "tỷ lệ 70% ở Điều 99")), [NEW])
        self.assertEqual(reply.notes[0], "Nguồn tìm được chỉ trả lời một phần câu hỏi.")

    def test_no_answer_in_the_passages_is_said_with_the_texts_found(self):
        reply = self.answer(FakeSpecialist([]), [NEW])
        self.assertEqual(reply.lines, [])
        self.assertIn("không đủ để trả lời", reply.notes[0])
        self.assertIn("14/2026/TT-BCT", reply.notes[1])


if __name__ == "__main__":
    unittest.main()
