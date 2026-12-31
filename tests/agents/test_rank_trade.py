"""Lists of markets and groups of goods. The figures are made up."""
import unittest
from dataclasses import replace

from agents.test_compare_trade import FakeGateway, row
from mi.agents.figures.application.answer_from_figures import read_trade
from mi.agents.figures.application.rank_trade import rank_trade
from mi.agents.figures.domain.trade_question import Ranking, TradeQuestion

COFFEE = TradeQuestion("COFFEE", "Cà phê", "WLD", "Thế giới", "X", 2026)
ALL = TradeQuestion("TOTAL", "Tất cả hàng hóa", "WLD", "Thế giới", "X", 2026, 2025)


def goods(year, *figures):
    return [row(year, 11, usd * 10**9, commodity=code, parent=parent) for code, usd, parent in figures]


class RankTradeTest(unittest.TestCase):
    def texts(self, rows, ranking):
        return [c.text for c in rank_trade(FakeGateway(*rows), ranking).claims]

    def test_largest_markets_with_their_share_of_the_world(self):
        rows = [row(2026, 11, 10**9)] + [row(2026, 11, usd * 10**6, usd * 10**5, partner=p)
                                         for p, usd in (("ITA", 100), ("DEU", 300), ("JPN", 200))]
        self.assertEqual(self.texts(rows, Ranking("markets", COFFEE, "value", 2, None)), [
            "2 thị trường xuất khẩu cà phê lớn nhất 11 tháng đầu năm 2026, từ lớn đến nhỏ:",
            "- Nước DEU: 300,0 triệu USD (30,0 nghìn tấn), chiếm 30,0%.",
            "- Nước JPN: 200,0 triệu USD (20,0 nghìn tấn), chiếm 20,0%."])

    def test_group_inside_another_and_what_is_left_over_are_not_listed(self):
        rows = goods(2026, ("TOTAL", 100, None), ("OTHER_GOODS", 40, None), ("TEXTILES", 30, None), ("FABRICS", 20, "TEXTILES"),
                     ("RICE", 5, None))
        texts = self.texts(rows, Ranking("goods", ALL, "value", 5, None))
        self.assertEqual([t.split(":")[0] for t in texts[1:]], ["- Nhóm TEXTILES", "- Nhóm RICE"])

    def test_growth_among_the_largest(self):
        rows = goods(2026, ("TOTAL", 100, None), ("A", 40, None), ("B", 30, None), ("C", 2, None)) + goods(
            2025, ("TOTAL", 90, None), ("A", 40, None), ("B", 20, None), ("C", 1, None))
        texts = self.texts(rows, Ranking("goods", ALL, "growth", 5, 2))
        self.assertIn("- Nhóm B: 30,00 tỷ USD, chiếm 30,0%, tăng 50,0% so với 20,00 tỷ USD.", texts[1])
        self.assertEqual(len(texts), 3)

    def test_only_what_fell_is_listed_by_amount(self):
        rows = goods(2026, ("TOTAL", 100, None), ("A", 40, None), ("B", 30, None), ("C", 1, None)) + goods(
            2025, ("TOTAL", 110, None), ("A", 45, None), ("B", 20, None), ("C", 2, None))
        texts = self.texts(rows, Ranking("goods", ALL, "fall", 15, None))
        self.assertIn("2 trong 3 nhóm hàng", texts[0])
        self.assertEqual([t.split(":")[0] for t in texts[1:]], ["- Nhóm A", "- Nhóm C"])

    def test_buyers_are_listed_and_named_as_such_when_the_goods_are_not_imported(self):
        exports = [row(2026, 11, 10**9), row(2026, 11, 3 * 10**8, 10**8, partner="DEU")]

        class ByFlow:
            def call(self, tool, **args):
                return FakeGateway(*(exports if args.get("flow") == "X" else [])).call(tool, **args)
        imports = Ranking("markets", replace(COFFEE, flow="M"), "value", 5, None)
        got = read_trade(ByFlow(), [imports])
        self.assertIn("thị trường xuất khẩu cà phê", got.claims[0].text)
        self.assertIn("không có số nhập khẩu cà phê", got.notes[0])
        exports.clear()
        self.assertEqual(read_trade(ByFlow(), [imports]).notes, ["Chưa có số liệu 2026 của nhập khẩu cà phê."])

    def test_nothing_is_ranked_without_figures(self):
        got = rank_trade(FakeGateway(row(2026, 11, 10**9)), Ranking("markets", COFFEE, "value", 5, None))
        self.assertEqual(got.claims, [])
        self.assertIn("Chưa có số liệu", got.notes[0])


if __name__ == "__main__":
    unittest.main()
