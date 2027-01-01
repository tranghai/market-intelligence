"""Whose amount it is. The first passage follows the newsletter of the Ministry of Industry and Trade of 21 December
2026 on coffee; the others are made up."""
import unittest

from mi.agents.evidence.domain.names import misnamed
from mi.agents.evidence.domain.passages import Passage

COFFEE = ("11 tháng năm 2026, xuất khẩu cà phê sang Trung Quốc đạt 65,7 nghìn tấn, trị giá 332,5 triệu USD, tăng 46,0% về "
          "lượng và tăng 47,3% về trị giá. Trong đó, cà phê Robusta đạt 32,0 nghìn tấn, trị giá 142,5 triệu USD, tăng 11,9% "
          "về lượng và tăng 16,9% về trị giá. Cà phê Arabica đạt 8,4 nghìn tấn, trị giá 58,6 triệu USD, tăng 302,4% về lượng "
          "và tăng 370,2% về trị giá; cà phê chế biến tăng 42,6%, đạt 130,1 triệu USD.")
USA = ("Tháng 10/2026, xuất khẩu sang Hoa Kỳ đạt 14,2 tỷ USD. Trong đó, máy vi tính, sản phẩm điện tử và linh kiện đạt kim ngạch "
       "lớn nhất với 7,8 tỷ USD; hàng dệt, may đạt 1,43 tỷ USD, tăng 6,9%; gỗ và sản phẩm gỗ đạt gần 894 triệu USD, tăng 5,9%.")
SURPLUS = ("Xuất siêu sang Hoa Kỳ đạt 140,10 tỷ USD, tăng 26,2%; nhập siêu từ Trung Quốc 134,94 tỷ USD, tăng 43,2%; nhập siêu từ "
           "Hàn Quốc 48,63 tỷ USD, tăng 91,1%.")
REMARKS = ("Xuất khẩu cà phê đạt 7,55 tỷ USD. Kim ngạch này giảm mạnh 5,3%. Nguyên nhân chủ yếu do thị trường thế giới dư cung, "
           "khiến giá giảm 20,1%. Với Robusta, lượng đạt 32,0 nghìn tấn. Theo Hiệp hội, Việt Nam đã bán 1,67 triệu tấn cà phê.")


def wrong_in(sentence, text):
    return misnamed(sentence, [Passage("w1", None, "Bản tin", "moit.gov.vn", text)])


class MisnamedTest(unittest.TestCase):
    def test_the_sentence_that_mixed_up_three_kinds_of_coffee_is_refused(self):
        """Section 2 of the brief of 1 January 2027."""
        found = wrong_in("Riêng xuất khẩu sang Trung Quốc, cà phê Robusta đạt 8,4 nghìn tấn, trị giá 58,6 triệu USD; cà phê chế biến "
                         "đạt 32,0 nghìn tấn, trị giá 142,5 triệu USD, tăng 302,4% về lượng và tăng 370,2% về trị giá.", COFFEE)
        self.assertEqual(len(found), 6, found)
        self.assertEqual(found[0], "8,4 nghìn tấn (đoạn ghi cho Cà phê Arabica)")

    def test_an_amount_of_another_country_or_group_is_refused(self):
        for sentence, text in (("Việt Nam nhập siêu từ Hàn Quốc 134,94 tỷ USD.", SURPLUS),
                               ("Nhập siêu từ Trung Quốc tăng 91,1%.", SURPLUS),
                               ("Dệt may sang Hoa Kỳ đạt 894 triệu USD.", USA)):
            self.assertEqual(len(wrong_in(sentence, text)), 1, sentence)

    def test_right_names_pass_in_any_order_and_wording(self):
        for sentence, text in (
                ("Cà phê Arabica đạt 8,4 nghìn tấn, trị giá 58,6 triệu USD; cà phê Robusta đạt 32,0 nghìn tấn, tăng 11,9%.", COFFEE),
                ("Việt Nam bán sang Trung Quốc 32,0 nghìn tấn cà phê Robusta và 8,4 nghìn tấn cà phê Arabica.", COFFEE),
                ("Trung Quốc mua 130,1 triệu USD cà phê chế biến, tăng 42,6%.", COFFEE),
                ("Arabica tăng mạnh nhất, 302,4% về lượng.", COFFEE),
                ("Cà phê sang Trung Quốc đạt 332,5 triệu USD, tăng 47,3%.", COFFEE),
                ("Xuất khẩu đồ gỗ sang Hoa Kỳ đạt 894 triệu USD, tăng 5,9%.", USA),
                ("Hoa Kỳ mua 1,43 tỷ USD hàng dệt may.", USA),
                ("Xuất khẩu sang Hoa Kỳ đạt 14,2 tỷ USD, riêng máy vi tính 7,8 tỷ USD.", USA),
                ("Việt Nam xuất siêu sang Hoa Kỳ 140,10 tỷ USD (tăng 26,2%), nhập siêu từ Trung Quốc 134,94 tỷ USD.", SURPLUS)):
            self.assertEqual(wrong_in(sentence, text), [], sentence)

    def test_remarks_between_the_name_and_the_amount_are_no_other_name(self):
        for sentence in ("Xuất khẩu cà phê đạt 7,55 tỷ USD, giảm 5,3%.", "Giá cà phê giảm 20,1%.", "Cà phê Robusta đạt 32,0 nghìn tấn.",
                         "Xuất khẩu cà phê đạt 1,67 triệu tấn."):
            self.assertEqual(wrong_in(sentence, REMARKS), [], sentence)

    def test_an_amount_that_stands_twice_may_belong_to_either(self):
        text = "Robusta tăng 5,0%; Arabica tăng 5,0%; Excelsa tăng 7,0%."
        self.assertEqual(wrong_in("Arabica tăng 5,0%.", text), [])
        self.assertEqual(len(wrong_in("Excelsa tăng 5,0%.", text)), 1)


if __name__ == "__main__":
    unittest.main()
