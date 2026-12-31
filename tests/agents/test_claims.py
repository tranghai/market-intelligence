"""Every number in a statement must be backed. The figures are made up."""
import unittest
from datetime import date
from decimal import Decimal

from mi.agents.evidence.domain.claims import Claim, causes, unbacked, write
from mi.agents.evidence.domain.facts import Fact, NotComparable, Period, change, unit_price

NEW, OLD = Period(date(2026, 1, 1), date(2026, 11, 30)), Period(date(2025, 1, 1), date(2025, 11, 30))


def usd(value, period=NEW):
    return Fact(Decimal(value), "USD", (period,), ("e1",))


def kg(value, period=NEW):
    return Fact(Decimal(value), "kg", (period,), ("e2",))


class UnbackedTest(unittest.TestCase):
    def unbacked(self, text, *facts, **kw):
        return unbacked(Claim(text, facts, **kw))

    def test_rounded_number_is_backed(self):
        for text in ("7.551,5 triệu USD", "7,55 tỷ USD", "7.551.457.216 USD", "7.551 triệu USD"):
            self.assertEqual(self.unbacked(text, usd(7551457216)), [], text)

    def test_wrong_number_or_unit_is_not(self):
        for text in ("7.551,6 triệu USD", "7,56 tỷ USD", "7.551,5 tỷ USD", "7.551,5 nghìn tấn", "7.551,5 tỷ đồng"):
            self.assertEqual(len(self.unbacked(text, usd(7551457216))), 1, text)

    def test_direction_must_match(self):
        fall = change(usd(90), usd(100, OLD))
        self.assertEqual(self.unbacked("giảm 10,0%", fall), [])
        self.assertEqual(self.unbacked("tăng 10,0%", fall), ["tăng 10,0%"])

    def test_direction_of_an_amount_must_match_too(self):
        gap = Fact(Decimal(-2 * 10**9), "USD", (NEW, OLD), ())
        self.assertEqual(unbacked(Claim("thấp hơn 2,00 tỷ USD", (gap,))), [])
        self.assertEqual(unbacked(Claim("cao hơn 2,00 tỷ USD", (gap,))), ["cao hơn 2,00 tỷ USD"])

    def test_share_is_not_growth(self):
        part = Fact(Decimal("13.1"), "share", (NEW,), ())
        self.assertEqual(unbacked(Claim("chiếm 13,1%", (part,))), [])
        self.assertEqual(unbacked(Claim("tăng 13,1%", (part,))), ["tăng 13,1%"])

    def test_plain_numbers_must_come_from_the_period(self):
        self.assertEqual(self.unbacked("11 tháng đầu năm 2026", usd(1)), [])
        self.assertEqual(self.unbacked("12 tháng năm 2027", usd(1)), ["12", "2027"])

    def test_numbers_in_a_name_are_no_figures(self):
        self.assertEqual(self.unbacked("ô tô 9 chỗ", usd(1), names=("ô tô 9 chỗ",)), [])
        self.assertEqual(self.unbacked("ô tô 9 chỗ", usd(1)), ["9"])

    def test_what_write_prints_is_backed(self):
        for fact in (usd(7551457216), usd(17880422322), kg(1669337000), unit_price(usd(7551457216), kg(1669337000))):
            self.assertEqual(self.unbacked(write(fact), fact), [], write(fact))


class CausesTest(unittest.TestCase):
    def test_a_reason_is_found(self):
        self.assertEqual(causes("Trị giá tăng nhanh hơn lượng là do giá bình quân tăng 63,9%."), ["do"])
        self.assertEqual(causes("Nhờ giá tăng, trị giá tăng."), ["Nhờ"])

    def test_a_comparison_gives_no_reason(self):
        for text in ("Lượng tăng 18,5% nhưng trị giá giảm 5,3%.", "Doanh nghiệp xuất khẩu dầu thô, vịt và bơ."):
            self.assertEqual(causes(text), [], text)


class CalculationTest(unittest.TestCase):
    def test_change_keeps_the_evidence_of_both(self):
        got = change(usd(150), Fact(Decimal(100), "USD", (OLD,), ("e9",)))
        self.assertEqual((got.value, got.unit, got.evidence_ids), (50, "%", ("e1", "e9")))

    def test_different_months_are_refused(self):
        year = Period(date(2025, 1, 1), date(2025, 12, 31))
        for old in (usd(100, year), kg(100, OLD), usd(0, OLD)):
            with self.assertRaises(NotComparable):
                change(usd(150), old)

    def test_price_needs_the_same_period(self):
        self.assertEqual(unit_price(usd(5000), kg(2000)).value, 2500)
        with self.assertRaises(NotComparable):
            unit_price(usd(5000), kg(2000, OLD))


if __name__ == "__main__":
    unittest.main()
