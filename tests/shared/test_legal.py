"""Document numbers, agreements and the register of legal texts."""
import unittest

from mi.entrypoints.settings import REGISTRY_DIR
from mi.entrypoints.yaml_files import read_yaml
from mi.shared.domain.legal import (
    agreements_in,
    check_register,
    doc_number_of,
    doc_numbers_in,
    hs_codes_in,
    relation_seen_from,
)


class LegalTest(unittest.TestCase):
    def test_doc_number(self):
        self.assertEqual(doc_number_of("BỘ CÔNG THƯƠNG\nSố: 14/2026/TT-BCT\nCỘNG HÒA", "a.pdf"), "14/2026/TT-BCT")
        self.assertEqual(doc_number_of("Số : 5 / 2022 / TT - BCT", "a.pdf"), "05/2022/TT-BCT")
        self.assertEqual(doc_number_of("không có số", "EVFTA_11-2020_TT-BCT.pdf"), "11/2020/TT-BCT")
        self.assertIsNone(doc_number_of("Số lượng 12/2020 tấn; Thông tư số 11/2020/TT-BCT", "notes.txt"))

    def test_hs_codes_of_a_question(self):
        for question, codes in (("Quy tắc cho cà phê (mã HS 0901) sang EU năm 2026?", ["0901"]),
                                ("mã HS: 0901, 2101.11 và 09.02", ["0901", "210111", "0902"]), ("Nhóm 61.09 theo CPTPP?", ["6109"]),
                                ("5 nhóm hàng lớn nhất năm 2026?", []), ("Thông tư 14/2026/TT-BCT, biểu HS2022", [])):
            self.assertEqual(hs_codes_in(question), codes, question)

    def test_what_a_question_names(self):
        q = "So sánh cộng gộp trong rcep và EVFTA theo 5/2022/TT-BCT, khác RCEP cũ?"
        self.assertEqual((agreements_in(q), doc_numbers_in(q)), (["RCEP", "EVFTA"], ["05/2022/TT-BCT"]))

    def test_certificate_names_its_agreement(self):
        self.assertEqual(agreements_in("C/O mẫu E và form AK có thời hạn bao lâu?"), ["ACFTA", "AKFTA"])
        self.assertEqual(agreements_in("C/O mẫu AANZ đi Úc"), ["AANZFTA"])
        self.assertEqual(agreements_in("mẫu đơn xin cấp C/O mẫu EUR.1"), [])

    def test_relation_seen_from_each_side(self):
        relation = ("06/2020/TT-BCT", "amends", "03/2019/TT-BCT")
        self.assertEqual(relation_seen_from("06/2020/TT-BCT", *relation), ("03/2019/TT-BCT", "amended by 06/2020/TT-BCT"))
        self.assertEqual(relation_seen_from("03/2019/TT-BCT", *relation), ("06/2020/TT-BCT", "amends 03/2019/TT-BCT"))

    def test_register_file(self):
        texts = {t["doc_number"]: t for t in check_register(read_yaml(REGISTRY_DIR / "legal_register.yaml")["texts"])}
        self.assertIn({"relation": "repeals", "to_doc": "11/2020/TT-BCT"}, texts["14/2026/TT-BCT"]["relations"])
        for t in texts.values():
            for r in t.get("relations") or []:
                self.assertIn(r["to_doc"], texts, (t["doc_number"], r))

    def test_register_mistakes_are_refused(self):
        good = {"doc_number": "14/2026/TT-BCT", "title": "x"}
        for texts in ([{"doc_number": "bad", "title": "x"}], [good, good], [{"doc_number": "14/2026/TT-BCT"}],
                      [{**good, "effective_from": "10/05/2026"}],
                      [{**good, "relations": [{"relation": "changes", "to_doc": "11/2020/TT-BCT"}]}]):
            with self.assertRaises(ValueError):
                check_register(texts)


if __name__ == "__main__":
    unittest.main()
