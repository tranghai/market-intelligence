"""Which Customs tables there are and where each may be."""
import unittest
from datetime import date
from pathlib import Path

from mi.data_pipeline.domain.customs_tables import BASE, CODES, Table, TableCatalog, day_of, other_side

ADDRESSES = Path(__file__).resolve().parents[2] / "registry" / "customs_addresses.tsv"
TODAY = date(2026, 12, 23)


class CustomsTablesTest(unittest.TestCase):
    def test_other_side(self):
        url = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/1/7/2025-{}(vn-sb).pdf"
        self.assertEqual(other_side(url.format("t12-2n")), url.format("t12-2x"))
        self.assertEqual(other_side(url.format("T12-5X")), url.format("T12-5N"))

    def test_known_addresses(self):
        final = TableCatalog.from_tsv(ADDRESSES.read_text(encoding="utf-8")).final
        self.assertEqual(len(final), 120)                            # 30 months x 4 tables
        for (form, (y, m)), (status, url) in final.items():
            self.assertRegex(url, rf"^https://files[.]customs[.]gov[.]vn/CustomsCMS/TONG_CUC/202[56]/\d+/\d+/"
                                  rf"\d*{y}-T{m:02d}T-{CODES[form].upper()}\((VN|TV)-{'DC' if y == 2026 else 'CT'}\)")
            self.assertEqual(status, "dieuchinh" if y == 2026 else "chinhthuc")
            self.assertGreater((day_of(url).year, day_of(url).month), (y, m))

    def test_wanted_tables(self):
        catalog = TableCatalog.from_tsv(ADDRESSES.read_text(encoding="utf-8"))
        tables = catalog.wanted(TODAY)
        self.assertEqual((len(tables), len({catalog.file_name(t) for t in tables})), (140, 140))   # 35 months x 4
        self.assertEqual({t.flow for t in tables[:70]}, {"M"})       # imports first
        self.assertTrue(all(t.final == (t.month < (2026, 7)) for t in tables))
        self.assertEqual(catalog.file_name(Table("015.T", (2026, 6), True)), "015T_2026-06_dieuchinh.pdf")

    def test_country_table_near_its_twin(self):
        """Same day as the table by group until 2025 (4 April, 5 September), a few days later since 2026."""
        catalog = TableCatalog()
        for ym, day, first in (((2025, 3), "2025/4/4", "2025/4/4"), ((2025, 8), "2025/9/5", "2025/9/5"),
                               ((2026, 2), "2026/3/4", "2026/3/10")):
            found = {catalog.file_name(Table("016.T", ym, False)): f"{BASE}/{day}/{ym[0]}-t{ym[1]}-2n(vn-sb).pdf"}
            urls = list(catalog.candidates(Table("021.T", ym, False), found))
            self.assertEqual(urls[0], f"{BASE}/{first}/{ym[0]}-t{ym[1]}-5n(vn-sb).pdf")
            self.assertIn(f"{BASE}/{day}/{ym[0]}-t{ym[1]}-5n(vn-sb).pdf", urls)
            self.assertEqual(len(urls), len(set(urls)))


if __name__ == "__main__":
    unittest.main()
