"""Words of a question to codes."""
import unittest

from mi.retrieval.application.codes import find_codes

GOODS = {"TEXTILES": "Hàng dệt, may", "TEXTILE_LEATHER_INPUTS": "Nguyên phụ liệu dệt, may, da, giày",
         "PHONES": "Điện thoại các loại và linh kiện", "COFFEE": "Cà phê", "WOOD": "Gỗ và sản phẩm gỗ",
         "WOOD_PRODUCTS": "Sản phẩm gỗ", "ELECTRONICS": "Máy vi tính, sản phẩm điện tử và linh kiện", "RICE": "Gạo"}
COUNTRIES = {"JPN": "Nhật Bản", "GBR": "Anh", "USA": "Hoa Kỳ", "DEU": "Đức", "ITA": "Ý"}


class FakeNames:
    def names(self):
        return {kind: [{"kind": kind, "code": c, "name": n} for c, n in names.items()]
                for kind, names in (("commodity", GOODS), ("partner", COUNTRIES))}


class FindCodesTest(unittest.TestCase):
    def codes(self, text):
        got = find_codes(FakeNames(), text)
        return [c["code"] for c in got["commodities"]], [p["code"] for p in got["partners"]]

    def test_names_as_people_write_them(self):
        for text, want in {
            "Xuất khẩu dệt may sang Nhật Bản tăng hay giảm?": (["TEXTILES"], ["JPN"]),
            "xuất khẩu hàng dệt, may sang nhật bản": (["TEXTILES"], ["JPN"]),
            "điện thoại và điện tử sang Mỹ": (["PHONES", "ELECTRONICS"], ["USA"]),
            "gạo, cà phê sang Đức và Ý": (["RICE", "COFFEE"], ["DEU", "ITA"]),
            "COFFEE sang DEU": (["COFFEE"], ["DEU"]),
        }.items():
            self.assertEqual(self.codes(text), want, text)

    def test_longer_name_hides_the_shorter_one_in_it(self):
        self.assertEqual(self.codes("nhập khẩu nguyên phụ liệu dệt may da giày")[0], ["TEXTILE_LEATHER_INPUTS"])
        self.assertEqual(self.codes("sản phẩm gỗ")[0], ["WOOD_PRODUCTS"])

    def test_ordinary_words_are_not_countries(self):
        self.assertEqual(self.codes("anh cho ý kiến về cà phê"), (["COFFEE"], []))

    def test_unknown_words_give_nothing(self):
        self.assertEqual(self.codes("thời tiết hôm nay"), ([], []))


if __name__ == "__main__":
    unittest.main()
