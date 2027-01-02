"""Questions about trade that code reads without a model."""
import unittest

from mi.agents.figures.domain.plain_question import plain_plan
from mi.agents.figures.domain.trade_question import TradePlan


class PlainPlanTest(unittest.TestCase):
    def test_a_month_and_the_first_months_of_one_year(self):
        """Golden question IMP-01, refused on 2 January 2027 as figures of another kind."""
        question = "Kim ngạch nhập khẩu cả nước tháng 2 năm 2025 và 2 tháng đầu năm 2025 là bao nhiêu?"
        self.assertEqual(plain_plan(question, {}, {"WLD": "cả nước"}, 2026), TradePlan("M", ("TOTAL",), ("WLD",), 2025, months=2, month=2))

    def test_goods_markets_and_flows_are_read_by_name(self):
        for question, goods, markets, plan in (
                ("Xuất khẩu hàng dệt, may sang Nhật Bản tháng 3/2026?", {"TEXTILES": "hàng dệt may"}, {"JPN": "Nhật Bản"},
                 TradePlan("X", ("TEXTILES",), ("JPN",), 2026, month=3)),
                ("Trị giá xuất khẩu, nhập khẩu của Việt Nam cả năm 2025?", {}, {}, TradePlan("XM", ("TOTAL",), ("WLD",), 2025))):
            self.assertEqual(plain_plan(question, goods, markets, 2026), plan)

    def test_any_word_left_over_is_left_to_the_model(self):
        coffee = {"COFFEE": "cà phê"}
        for question in ("Kim ngạch xuất khẩu kỳ 1 tháng 3/2026 (1 đến 15/3)?", "Xuất khẩu quý 3/2026?", "Xuất khẩu của Đồng Nai năm 2024?",
                         "Xuất khẩu cà phê rang năm 2025?", "Xuất khẩu từ tháng 5 năm 2025?", "Dự báo xuất khẩu cà phê năm 2026?",
                         "Xuất khẩu tháng 2 năm 2025 tăng bao nhiêu so với tháng 1 năm 2025?", "Xuất khẩu năm 2024 và năm 2025?",
                         "Cà phê năm 2025?", "Xuất khẩu năm 2028?"):
            self.assertIsNone(plain_plan(question, coffee, {}, 2026), question)


if __name__ == "__main__":
    unittest.main()
