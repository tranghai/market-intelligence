"""One question from gateway rows to an answer. The figures are made up."""
import unittest

from mi.research.application.compare_trade import compare_trade
from mi.research.domain.trade_question import TradeQuestion

COFFEE = TradeQuestion("COFFEE", "Cà phê", "WLD", "Thế giới", "X", 2026, 2025)


def row(year, months, usd, kg=None, preliminary=False, **dimensions):
    full = months == 12
    return {"period_start": f"{year}-01-01", "period_end": f"{year}-{months:02}-28", "frequency": "Y" if full else "M",
            "dimensions": dimensions or ({} if full else {"ytd_months": months}), "value_usd": usd, "net_weight_kg": kg,
            "is_preliminary": preliminary, "evidence_id": f"{year}-{months}"}


class FakeGateway:
    def __init__(self, *rows):
        self.rows = rows

    def call(self, tool, **args):
        if tool == "get_evidence":
            return {"citation": f"Hải quan {args['evidence_id']}"}
        return {"rows": [r for r in self.rows if args["period_from"] <= r["period_start"] <= args["period_to"]]}


class CompareTradeTest(unittest.TestCase):
    def test_unfinished_year_is_compared_with_the_same_months(self):
        got = compare_trade(FakeGateway(row(2026, 10, 10**9), row(2026, 11, 12 * 10**8, 4 * 10**8, True),
                                        row(2025, 11, 15 * 10**8, 3 * 10**8, True), row(2025, 12, 2 * 10**9)), COFFEE)
        self.assertEqual([c.text for c in got.claims], [
            "Trị giá xuất khẩu cà phê 11 tháng đầu năm 2026: 1.200,0 triệu USD, giảm 20,0% so với 1.500,0 triệu USD của "
            "11 tháng đầu năm 2025.",
            "Lượng xuất khẩu cà phê 11 tháng đầu năm 2026: 400,0 nghìn tấn, tăng 33,3% so với 300,0 nghìn tấn của 11 tháng đầu năm 2025.",
            "Giá bình quân xuất khẩu cà phê 11 tháng đầu năm 2026: 3.000 USD/tấn, giảm 40,0% so với 5.000 USD/tấn của "
            "11 tháng đầu năm 2025."])
        self.assertIn("Chưa có số cả năm 2026", got.notes[0])
        self.assertIn("Số 2026 và 2025 là số sơ bộ", got.notes[1])
        self.assertEqual(got.sources, ["Hải quan 2026-11", "Hải quan 2025-11"])

    def test_share_of_foreign_companies_is_not_taken_for_the_total(self):
        got = compare_trade(FakeGateway(row(2026, 11, 900, ytd_months=11, ownership="fdi"), row(2026, 10, 10**8)), COFFEE)
        self.assertIn("10 tháng đầu năm 2026: 100,0 triệu USD", got.claims[0].text)

    def test_nothing_to_compare_with_is_said(self):
        got = compare_trade(FakeGateway(row(2026, 11, 10**8), row(2025, 12, 10**9)), COFFEE)
        self.assertEqual(len(got.claims), 1)
        self.assertIn("Không có số cùng kỳ 2025", got.notes[-1])

    def test_no_data_gives_no_claims(self):
        got = compare_trade(FakeGateway(), COFFEE)
        self.assertEqual((got.claims, got.sources), ([], []))
        self.assertIn("Chưa có số liệu 2026", got.notes[0])


if __name__ == "__main__":
    unittest.main()
