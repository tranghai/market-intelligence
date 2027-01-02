"""What an amount measures, and for when. BULLETIN follows the coffee page of the bulletin of the Ministry of Industry and
Trade of 11 December 2026 (40,8%, 91,1 and 65,7 thousand tonnes, 28,8% and 46,0% are its figures); the rest is made up."""
import unittest

from mi.agents.evidence.domain.clauses import clauses
from mi.agents.evidence.domain.measures import mismeasured
from mi.agents.evidence.domain.names import misnamed
from mi.agents.evidence.domain.passages import Passage

BULLETIN = ("Xuất khẩu cà phê sang EU chiếm 40,8% tổng kim ngạch trong 11 tháng năm 2026, đạt 726,9 nghìn tấn. Trong 11 tháng "
            "năm 2026, lượng cà phê xuất khẩu của Việt Nam sang Nga và Trung Quốc lần lượt\nđạt 91,1 nghìn tấn và 65,7 nghìn tấn, "
            "tăng tương ứng 28,8% và 46,0% so với cùng kỳ năm 2025.")
MONTH = ("Trong tháng 11, xuất khẩu gạo đạt 0,6 tỷ USD, tăng 5% so với tháng 10 và tăng 7% so với cùng kỳ; tính chung 11 tháng đạt "
         "7,5 tỷ USD, giảm 5,3%.")


def passage(text):
    return [Passage("w1", None, "Bản tin", "moit.gov.vn", text)]


class ClausesTest(unittest.TestCase):
    def test_amounts_counted_in_turn_stand_beside_their_names(self):
        for sentence, expected in (
                ("Xuất khẩu sang Nga và Trung Quốc lần lượt đạt 91,1 và 65,7 nghìn tấn",
                 ["Xuất khẩu sang Nga đạt 91,1 nghìn tấn", "Xuất khẩu sang Trung Quốc đạt 65,7 nghìn tấn"]),
                ("Gạo, cà phê và hạt điều tăng lần lượt 1,5%, 2% và 3%", ["Gạo tăng 1,5%", "cà phê tăng 2%", "hạt điều tăng 3%"])):
            self.assertEqual(clauses(sentence), expected)

    def test_a_list_that_does_not_match_its_names_is_left_alone(self):
        for sentence in ("Xuất khẩu sang Nga và Đức lần lượt đạt 1,1 nghìn tấn, 2,2 nghìn tấn và 3,3 nghìn tấn",
                         "Mức tăng tương ứng là 5%", "Hai bên lần lượt ký"):
            self.assertEqual(clauses(sentence), [sentence])


class MismeasuredTest(unittest.TestCase):
    def test_the_answer_on_china_of_2_january_2027_is_refused(self):
        found = mismeasured("Năm 2026, xuất khẩu cà phê của Việt Nam sang Trung Quốc đạt 65,7 nghìn tấn, tăng 40,8% so với cùng kỳ "
                            "năm 2025.", passage(BULLETIN))
        self.assertIn("65,7 nghìn tấn (đoạn ghi cho 11 tháng năm 2026, không phải cả năm 2026)", found)
        self.assertIn("40,8% (đoạn ghi là tỷ trọng, không phải mức tăng)", found)

    def test_an_excerpt_that_begins_inside_the_sentence_still_tells_a_share(self):
        self.assertEqual(len(mismeasured("Cà phê sang Trung Quốc tăng 40,8%.", passage("chiếm 40,8% tổng kim ngạch"))), 1)

    def test_a_country_cannot_take_the_growth_of_its_neighbour_in_the_list(self):
        for sentence in ("Xuất khẩu cà phê sang Trung Quốc tăng 28,8%.", "Xuất khẩu cà phê sang Nga đạt 65,7 nghìn tấn."):
            self.assertEqual(len(misnamed(sentence, passage(BULLETIN))), 1, sentence)
        swapped = "Xuất khẩu cà phê sang Nga và Trung Quốc lần lượt đạt 65,7 và 91,1 nghìn tấn."
        self.assertEqual(len(misnamed(swapped, passage(BULLETIN))), 2)

    def test_the_same_figures_read_right_pass(self):
        for sentence, text in (
                ("11 tháng đầu năm 2026, xuất khẩu cà phê sang Trung Quốc đạt 65,7 nghìn tấn, tăng 46,0% so với cùng kỳ năm 2025.", BULLETIN),
                ("Xuất khẩu cà phê sang Nga và Trung Quốc lần lượt đạt 91,1 và 65,7 nghìn tấn, tăng 28,8% và 46,0%.", BULLETIN),
                ("Đến hết tháng 11/2026, EU chiếm 40,8% kim ngạch, đạt 726,9 nghìn tấn.", BULLETIN),
                ("Tháng 11/2026, xuất khẩu gạo đạt 0,6 tỷ USD, tăng 7% so với cùng kỳ; 11 tháng đạt 7,5 tỷ USD.", MONTH),
                ("Xuất khẩu gạo giảm 5,3%.", MONTH)):
            self.assertEqual([*misnamed(sentence, passage(text)), *mismeasured(sentence, passage(text))], [], sentence)

    def test_a_month_is_not_the_first_months_and_growth_is_not_a_fall(self):
        for sentence in ("Tháng 11/2026, xuất khẩu gạo đạt 7,5 tỷ USD.", "11 tháng năm 2026, xuất khẩu gạo đạt 0,6 tỷ USD.",
                         "Xuất khẩu gạo tăng 5,3%."):
            self.assertEqual(len(mismeasured(sentence, passage(MONTH))), 1, sentence)

    def test_what_the_passage_leaves_open_is_no_reason(self):
        for text in ("Xuất khẩu gạo: 7,5 tỷ USD, 5,3%.", "Gạo tăng 5,3%. Cà phê giảm 5,3%. Tháng 10 và 11 tháng đạt 7,5 tỷ USD."):
            self.assertEqual(mismeasured("Năm 2026, xuất khẩu gạo đạt 7,5 tỷ USD, tăng 5,3%.", passage(text)), [], text)


if __name__ == "__main__":
    unittest.main()
