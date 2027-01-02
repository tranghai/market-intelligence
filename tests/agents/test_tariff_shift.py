"""Whether a rule of origin is called a change of tariff classification. ANY_HEADING is the row of Chapter 9 in Annex II of
Circular 14/2026/TT-BCT as the loader keeps it, with its columns mixed; the other rows are made up."""
import unittest

from mi.agents.evidence.application.checked_draft import checked_draft
from mi.agents.evidence.domain.claims import Draft, Sentence
from mi.agents.evidence.domain.passages import Passage
from mi.agents.evidence.domain.tariff_shift import shifts_not_in

ANY_HEADING = "Chương 9 Cà phê, chè, chè Paragoay và Sử dụng nguyên liệu từ bất kỳ Nhóm các loại gia vị. nào để sản xuất."
RULE = "Cà phê mã HS 0901 thuộc Chương 9, áp dụng tiêu chí “Sử dụng nguyên liệu từ bất kỳ Nhóm nào để sản xuất”"


def passage(text):
    return Passage("p1", "14/2026/TT-BCT", "EVFTA", "Phụ lục II", text)


class TariffShiftTest(unittest.TestCase):
    def found(self, sentence, text=ANY_HEADING, given=""):
        return shifts_not_in(sentence, [passage(text)], given)

    def test_the_explanations_of_2_january_2027_are_refused(self):
        for wrong in ("(thay đổi mã HS ở cấp Nhóm)", "(quy tắc chuyển đổi Chương - CC)", "(CTH)"):
            self.assertIn("gồm cả Nhóm của chính sản phẩm", " ".join(self.found(f"{RULE} {wrong}.")), wrong)

    def test_a_note_that_explains_another_rule_proves_nothing(self):
        note = "“từ bất kỳ Nhóm nào để sản xuất, ngoại trừ Nhóm của sản phẩm” (CTH)"
        self.assertEqual(len(self.found(f"{RULE} (CTH).", f"{ANY_HEADING}\n{note}")), 1)

    def test_the_rule_itself_passes(self):
        for right in (f"{RULE}.", f"{RULE}, kể cả Nhóm 0901.", f"{RULE}, không yêu cầu chuyển đổi mã HS."):
            self.assertEqual(self.found(right), [], right)

    def test_a_change_must_be_written_at_the_same_level(self):
        for sentence, text, refused in (
                ("Tiêu chí là CTH.", "Sản xuất từ bất kỳ Nhóm nào, ngoại trừ Nhóm của sản phẩm.", 0),
                ("Tiêu chí là chuyển đổi Chương (CC).", "Chuyển đổi đến Nhóm 09.01 từ bất kỳ Chương nào khác", 0),
                ("Tiêu chí là chuyển đổi mã HS ở cấp 4 số.", "CTH hoặc RVC40", 0),
                ("Tiêu chí là CC.", "CTH hoặc RVC40", 1),
                ("Hàng phải chuyển đổi mã HS.", "Xuất xứ thuần túy", 1),
                ("Thông tư 32/2022 thay đổi mẫu C/O.", "Xuất xứ thuần túy", 0)):
            self.assertEqual(len(self.found(sentence, text)), refused, sentence)

    def test_the_question_may_bring_in_the_term(self):
        self.assertEqual(self.found("Cà phê không dùng tiêu chí CTH.", given="Cà phê có phải đạt CTH không?"), [])

    def test_the_model_is_told_and_writes_again(self):
        drafts = [Draft((Sentence(f"{RULE} (CTH).", (1,)),)), Draft((Sentence(f"{RULE}.", (1,)),))]
        told = []

        def write(question, passages, problems):
            told.append(list(problems))
            return drafts.pop(0)
        checked = checked_draft(write, "Quy tắc xuất xứ của cà phê?", [passage(f"{RULE}.")])
        self.assertEqual([s.text for s in checked.sentences], [f"{RULE}."])
        self.assertIn("không phải chuyển đổi mã HS", told[1][0])


if __name__ == "__main__":
    unittest.main()
