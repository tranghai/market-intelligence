"""NSO monthly reports: figures read from sentences."""
import json
import os
import unicodedata
import unittest
from decimal import Decimal
from pathlib import Path

from made_up_sources import NSO_LISTING, nso_page
from mi.data_pipeline.infrastructure.sources.nso import (
    parse_report,
    parse_services,
    period_of_title,
    published_on,
    report_links,
)


class NsoParseTest(unittest.TestCase):
    def test_titles(self):
        cases = {"Báo cáo tình hình kinh tế – xã hội tháng Mười Một và 11 tháng năm 2026": (2026, 11),
                 "Báo cáo tình hình kinh tế – xã hội quý III và 9 tháng năm 2026": (2026, 9),
                 "Báo cáo tình hình kinh tế – xã hội Quý II và sáu tháng đầu năm 2026": (2026, 6),
                 "Báo cáo tình hình kinh tế – xã hội quý I năm 2026": (2026, 3),
                 "Báo cáo tình hình kinh tế – xã hội tháng Hai năm 2026": (2026, 2),
                 "Báo cáo tình hình kinh tế – xã hội quý IV và năm 2026": (2026, 12),
                 "Một số nét chính tình hình kinh tế": None}
        for title, want in cases.items():
            self.assertEqual(period_of_title(title), want, title)

    def test_listing_keeps_reports_only(self):
        self.assertEqual([u.rsplit("/", 2)[-2] for u, _ in report_links(NSO_LISTING)],
                         ["report-11", "report-10", "report-9"])

    def test_figures_and_quotes(self):
        page = nso_page("Mười Một", 11, 2026, "65,32", "1.564,68", "03/12/2026")
        self.assertEqual(str(published_on(page)), "2026-12-03")
        points, skipped = parse_report(page, year=2026, month=11)
        got = {(p.flow_code, p.partner[1], json.dumps(p.dimensions, sort_keys=True)): p.value_usd for p in points}

        def b(v):
            return Decimal(v) * 1_000_000_000
        self.assertEqual(got, {
            ("X", "WLD", "{}"): b("65.32"),
            ("X", "WLD", '{"ytd_months": 11}'): b("1564.68"),
            ("X", "WLD", '{"ownership": "domestic", "ytd_months": 11}'): b("100.00"),
            ("X", "WLD", '{"ownership": "fdi", "ytd_months": 11}'): b("400.50"),
            ("M", "WLD", "{}"): b("44.00"),
            ("M", "WLD", '{"ytd_months": 11}'): b("480.25"),
            ("M", "WLD", '{"ownership": "domestic", "ytd_months": 11}'): b("130.00"),
            ("M", "WLD", '{"ownership": "fdi", "ytd_months": 11}'): b("350.25"),
            ("X", "USA", '{"ytd_months": 11}'): b("150.00"),
            ("M", "CHN", '{"ytd_months": 11}'): b("200.00"),
        })
        self.assertEqual(skipped, [])
        for p in points:
            self.assertTrue(p.is_preliminary)
            self.assertLessEqual(len(p.locator["quote"]), 300)
            self.assertIn(f"{p.value_usd / 1_000_000_000:.2f}".replace(".", ","), p.locator["quote"].replace(".", ""))
        ytd = [p for p in points if p.dimensions.get("ytd_months")]
        self.assertTrue(all(str(p.period_start) == "2026-01-01" and str(p.period_end) == "2026-11-30" for p in ytd))

    def test_short_subheadings(self):
        """Some months head the paragraphs "Xuất khẩu hàng hóa" instead of "Kim ngạch xuất khẩu hàng hóa"."""
        page = nso_page("Mười", 10, 2026, "64,67", "499,24", "03/11/2026")
        page = page.replace("<strong>Kim ngạch xuất khẩu hàng hóa</strong>", "<strong>Xuất khẩu hàng hóa</strong></p><p>")
        page = page.replace("<strong>Kim ngạch nhập khẩu hàng hóa</strong>", "<strong>Nhập khẩu hàng hóa</strong></p><p>")
        points, skipped = parse_report(page, year=2026, month=10)
        self.assertEqual((len(points), skipped), (10, []))
        month_x = [p for p in points if p.flow_code == "X" and p.dimensions == {}][0]
        self.assertEqual(str(month_x.value_usd), "64670000000.00")

    def test_subheading_before_the_same_words(self):
        for mark in (":</strong> ", "</strong></p><p>+ "):
            page = nso_page("Mười", 10, 2026, "64,67", "499,24", "03/11/2026")
            for word in ("xuất", "nhập"):
                page = page.replace(f"<strong>Kim ngạch {word} khẩu hàng hóa</strong>",
                                    f"<strong>{word.capitalize()} khẩu hàng hóa{mark}Kim ngạch {word} khẩu hàng hóa")
            points, skipped = parse_report(page, year=2026, month=10)
            self.assertEqual((len(points), skipped), (10, []), mark)

    def test_missing_section_is_reported(self):
        points, skipped = parse_report("<article><p>a) Công nghiệp</p></article>", year=2026, month=11)
        self.assertEqual((points, skipped), ([], [{"reason": "trade_section_not_found"}]))

    def services(self, text, year, month):
        points, skipped = parse_services(f"<p>{text}</p>", year=year, month=month)
        return [(p.indicator[1], str(p.period_start), int(p.value) if p.value > 100 else str(p.value)) for p in points], skipped

    def test_the_wordings_of_retail_and_freight(self):
        """One text for each way of writing met in the reports of 2025 and 2026; the figures are made up."""
        retail = "Tổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng"
        month = f"<em>{retail} </em>theo giá hiện hành tháng Tám năm 2026 ước đạt 600,5 nghìn tỷ đồng, tăng 1,1% so với tháng " \
                "trước và tăng 12,5% so với cùng kỳ năm trước. "
        want = [("RETAIL_SERVICES_REVENUE", "2026-08-01", 600500), ("RETAIL_SERVICES_REVENUE", "2026-01-01", 5000100),
                ("RETAIL_SERVICES_GROWTH", "2026-08-01", "12.5"), ("RETAIL_SERVICES_GROWTH", "2026-01-01", "13.5"),
                ("FREIGHT_TONNES", "2026-08-01", 300500000), ("FREIGHT_TONNES", "2026-01-01", 2200100000)]
        for than, tonnes in (("cùng kỳ năm trước", "triệu tấn hàng hóa vận chuyển"), ("cùng kỳ năm 2025", "triệu tấn"),
                             ("năm trước", "triệu tấn vận chuyển")):
            text = (month + f"Tính chung tám tháng năm 2026, {retail.lower()} theo giá hiện hành ước đạt 5.000,1 nghìn tỷ "
                    f"đồng, tăng 13,5% so với {than}. Vận tải hàng hóa tháng Tám ước đạt 300,5 {tonnes}, tăng 9,9%. Tính "
                    f"chung tám tháng năm 2026, vận tải hàng hóa ước đạt 2.200,1 {tonnes}, tăng 9,8%.")
            for form in ("NFC", "NFD"):          # NSO mixes both in one page
                self.assertEqual(self.services(unicodedata.normalize(form, text), 2026, 8), (want, []), (than, form))

    def test_january_is_asked_for_once(self):
        text = "Tổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng tháng Một năm 2025 ước đạt 500,5 nghìn tỷ đồng, tăng " \
               "2,2% so với tháng trước và tăng 9,1% so với cùng kỳ năm trước."
        self.assertEqual(self.services(text, 2025, 1), (
            [("RETAIL_SERVICES_REVENUE", "2025-01-01", 500500), ("RETAIL_SERVICES_GROWTH", "2025-01-01", "9.1")],
            [{"reason": "figure_not_found", "indicator": "FREIGHT_TONNES", "from": "2025-01-01"}]))

    def test_a_quarter_is_not_taken_for_a_month(self):
        text = "Vận tải hàng hóa quý IV/2025 ước đạt 700,5 triệu tấn hàng hóa vận chuyển, tăng 9,9% so với cùng kỳ năm trước."
        points, skipped = self.services(text, 2025, 12)
        self.assertEqual((points, len(skipped)), ([], 6))

    @unittest.skipUnless(os.environ.get("MI_SAMPLES_DIR"), "real sample files are kept outside the repo")
    def test_real_november_2026_report(self):
        page = (Path(os.environ["MI_SAMPLES_DIR"]) / "nso_ktxh_T11-2026.html").read_text(encoding="utf-8")
        points, skipped = parse_report(page, year=2026, month=11)
        self.assertEqual((len(points), skipped), (10, []))
        x_ytd = [p for p in points if p.flow_code == "X" and p.dimensions == {"ytd_months": 11}][0]
        self.assertEqual(str(x_ytd.value_usd), "564680000000.00")


if __name__ == "__main__":
    unittest.main()
