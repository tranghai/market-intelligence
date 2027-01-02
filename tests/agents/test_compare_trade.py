"""One question from gateway rows to an answer. The figures are made up."""
import unittest
from calendar import monthrange
from dataclasses import replace

from mi.agents.evidence.domain.claims import Sentence, unbacked
from mi.agents.figures.application.answer_from_figures import problems, read_trade
from mi.agents.figures.application.compare_trade import compare_trade
from mi.agents.figures.domain.trade_question import TradeQuestion

COFFEE = TradeQuestion("COFFEE", "Cà phê", "WLD", "Thế giới", "X", 2026, 2025)


def row(year, months, usd, kg=None, preliminary=False, *, month=None, commodity="COFFEE", parent=None, partner="WLD",
        pieces=None, **dimensions):
    """The first months of a year, or one month alone."""
    full, first, last = months == 12, month or 1, month or months
    return {"period_start": f"{year}-{first:02}-01", "period_end": f"{year}-{last:02}-{monthrange(year, last)[1]}",
            "frequency": "Y" if full else "M", "value_usd": usd, "net_weight_kg": kg, "is_preliminary": preliminary,
            "dimensions": ({} if full or month else {"ytd_months": months}) | dimensions,
            "quantity": pieces, "quantity_unit": "COUNT" if pieces else None,
            "commodity": commodity, "commodity_parent": parent, "commodity_name": f"Nhóm {commodity}",
            "partner": partner, "partner_name": f"Nước {partner}",
            "evidence_id": f"{year}-{month or months}-{commodity}-{partner}"}


class FakeGateway:
    """Filters as query_metric does."""

    def __init__(self, *rows):
        self.rows = rows

    def call(self, tool, **args):
        if tool == "get_evidence":
            return {"citation": f"Hải quan {args['evidence_id']}"}
        return {"rows": [r for r in self.rows if args["period_from"] <= r["period_end"] and r["period_start"] <= args["period_to"]
                         and r["commodity"] in args.get("commodity", [r["commodity"]])
                         and r["partner"] in args.get("partner", [r["partner"]])]}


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
        self.assertEqual(got.sources, ["Hải quan 2026-11-COFFEE-WLD", "Hải quan 2025-11-COFFEE-WLD"])

    def test_share_of_foreign_companies_is_not_taken_for_the_total(self):
        got = compare_trade(FakeGateway(row(2026, 11, 900, ownership="fdi"), row(2026, 10, 10**8)), COFFEE)
        self.assertIn("10 tháng đầu năm 2026: 100,0 triệu USD", got.claims[0].text)

    def test_nothing_to_compare_with_is_said(self):
        got = compare_trade(FakeGateway(row(2026, 11, 10**8), row(2025, 12, 10**9)), COFFEE)
        self.assertEqual(len(got.claims), 1)
        self.assertIn("Không có số cùng kỳ 2025", got.notes[-1])

    def test_no_data_gives_no_claims(self):
        got = compare_trade(FakeGateway(), COFFEE)
        self.assertEqual((got.claims, got.sources), ([], []))
        self.assertIn("Chưa có số liệu 2026", got.notes[0])

    def test_one_month_alone_is_not_taken_for_the_first_months(self):
        rows = FakeGateway(row(2026, 1, 10**8, month=3), row(2026, 3, 5 * 10**8), row(2025, 1, 2 * 10**8, month=3))
        got = compare_trade(rows, replace(COFFEE, month=3))
        self.assertIn("tháng 3/2026: 100,0 triệu USD, giảm 50,0% so với 200,0 triệu USD của tháng 3/2025", got.claims[0].text)

    def test_owners_are_the_foreign_part_and_the_rest(self):
        rows = [row(y, 11, usd * 10**9, commodity="TOTAL", **own) for y, usd, own in
                ((2026, 500, {}), (2026, 400, {"ownership": "fdi"}), (2025, 400, {}), (2025, 300, {"ownership": "fdi"}))]
        question = replace(COFFEE, commodity="TOTAL", commodity_name="Tất cả hàng hóa", owners=("fdi", "domestic"))
        fdi, domestic = [c.text for c in compare_trade(FakeGateway(*rows), question).claims[1:]]
        self.assertIn("khu vực FDI 11 tháng đầu năm 2026: 400,00 tỷ USD, tăng 33,3%", fdi)
        self.assertIn("chiếm 80,0% cả nước", fdi)
        self.assertIn("khu vực trong nước 11 tháng đầu năm 2026: 100,00 tỷ USD, tăng 0,0%", domestic)

    def test_owners_of_one_group_of_goods_are_not_known(self):
        got = compare_trade(FakeGateway(row(2026, 11, 10**8)), replace(COFFEE, against=None, owners=("fdi",)))
        self.assertEqual(len(got.claims), 1)
        self.assertIn("chỉ có ở mức cả nước", got.notes[-1])

    def test_share_of_a_market(self):
        rows = FakeGateway(row(2026, 11, 10**9), row(2026, 11, 2 * 10**8, partner="DEU"))
        got = compare_trade(rows, replace(COFFEE, partner="DEU", partner_name="Đức", against=None, share=True))
        self.assertIn("chiếm 20,0% của xuất khẩu cà phê (1.000,0 triệu USD)", got.claims[-1].text)

    def test_months_against_a_whole_year_are_not_called_growth(self):
        got = compare_trade(FakeGateway(row(2026, 11, 12 * 10**9), row(2025, 11, 9 * 10**9), row(2025, 12, 10**10)),
                            replace(COFFEE, against_whole_year=True))
        self.assertIn("đã vượt cả năm 2025: 12,00 tỷ USD so với 10,00 tỷ USD, cao hơn 2.000,0 triệu USD", got.claims[0].text)
        self.assertIn("không phải tốc độ tăng", got.notes[-1])

    def test_cars_are_counted_in_pieces(self):
        got = compare_trade(FakeGateway(row(2026, 11, 10**8, pieces=24695)), replace(COFFEE, against=None))
        self.assertIn("24.695 chiếc", got.claims[-1].text)


class BothFlowsTest(unittest.TestCase):
    EXPORTS = replace(COFFEE, commodity="TOTAL", commodity_name="Tất cả hàng hóa")

    def read(self, *rows):
        """Rows of both flows; the gateway gives only those of the flow asked for."""
        class ByFlow(FakeGateway):
            def call(self, tool, **args):
                got = super().call(tool, **args)
                return got if tool == "get_evidence" else {"rows": [r for r in got["rows"] if r["flow"] == args["flow"]]}
        return read_trade(ByFlow(*rows), [self.EXPORTS, replace(self.EXPORTS, flow="M")])

    def test_exports_imports_and_what_lies_between_them(self):
        """Section 1 of the four-sector brief of 1 January 2027 gave exports alone."""
        got = self.read(*(row(year, 11, usd * 10**9, commodity="TOTAL") | {"flow": flow, "evidence_id": f"{flow}{year}"}
                          for year, flow, usd in ((2026, "X", 500), (2026, "M", 520), (2025, "X", 400), (2025, "M", 385))))
        exports, imports, between = [c.text for c in got.claims]
        self.assertIn("xuất khẩu tất cả hàng hóa 11 tháng đầu năm 2026: 500,00 tỷ USD, tăng 25,0%", exports)
        self.assertIn("nhập khẩu tất cả hàng hóa 11 tháng đầu năm 2026: 520,00 tỷ USD, tăng 35,1%", imports)
        self.assertEqual(between, "Cán cân thương mại tất cả hàng hóa: 11 tháng đầu năm 2026 nhập siêu 20,00 tỷ USD, "
                                  "11 tháng đầu năm 2025 xuất siêu 15,00 tỷ USD.")
        self.assertEqual((unbacked(got.claims[2]), got.is_list, got.partial), ([], True, False))
        self.assertEqual(got.as_written()[between], ("X2026", "M2026", "X2025", "M2025"))

    def test_without_imports_the_answer_is_partial_and_says_so(self):
        got = self.read(row(2026, 11, 5 * 10**9, commodity="TOTAL") | {"flow": "X"}, row(2025, 11, 4 * 10**9, commodity="TOTAL") | {"flow": "X"})
        self.assertEqual((len(got.claims), got.partial), (1, True))
        self.assertIn("Chưa có số liệu 2026 của nhập khẩu tất cả hàng hóa.", got.notes)

    def test_different_months_have_no_balance(self):
        got = self.read(row(2026, 11, 5 * 10**9, commodity="TOTAL") | {"flow": "X"}, row(2026, 10, 4 * 10**9, commodity="TOTAL") | {"flow": "M"})
        self.assertEqual((len(got.claims), got.partial), (2, True))
        self.assertIn("khác kỳ", " ".join(got.notes))


class LeftOutTest(unittest.TestCase):
    """Golden question EXP-12: twice the model wrote about all companies and the domestic ones, and left out the foreign ones."""

    def setUp(self):
        rows = [row(2026, 11, 560 * 10**9, commodity="TOTAL"), row(2026, 11, 460 * 10**9, commodity="TOTAL", ownership="fdi"),
                row(2025, 11, 430 * 10**9, commodity="TOTAL"), row(2025, 11, 330 * 10**9, commodity="TOTAL", ownership="fdi")]
        self.owners = TradeQuestion("TOTAL", "Tất cả hàng hóa", "WLD", "Thế giới", "X", 2026, 2025, 11, owners=("fdi", "domestic"))
        self.whole, self.fdi, self.domestic = compare_trade(FakeGateway(*rows), self.owners).claims

    def told(self, *numbers):
        claims = [self.whole, self.fdi, self.domestic]
        return " ".join(problems([Sentence(claims[n - 1].text, (n,)) for n in numbers], claims))

    def test_an_owner_asked_about_cannot_be_left_out(self):
        self.assertIn("bỏ sót phần được hỏi: xuất khẩu tất cả hàng hóa của khu vực FDI", self.told(1, 3))
        self.assertEqual(self.told(2, 3), "")

    def test_a_claim_named_but_not_told_is_left_out_too(self):
        draft = [Sentence(self.domestic.text, (2, 3))]
        self.assertIn("khu vực FDI", problems(draft, [self.whole, self.fdi, self.domestic])[0])

    def test_each_period_asked_about_needs_a_figure(self):
        january, both = replace(COFFEE, against=None, month=1), replace(COFFEE, against=None, months=2)
        claims = read_trade(FakeGateway(row(2026, 1, 10**8, month=1), row(2026, 2, 3 * 10**8)), [january, both]).claims
        self.assertIn("tháng 1/2026", problems([Sentence(claims[1].text, (2,))], claims)[0])
        self.assertEqual(problems([Sentence(c.text, (n,)) for n, c in enumerate(claims, 1)], claims), [])


if __name__ == "__main__":
    unittest.main()
