"""Customs PDF tables: rows, columns and values."""
import os
import unittest
from pathlib import Path

from made_up_sources import T013_2026, T021, customs_page, t013, t016, t020, t021
from mi.data_pipeline.infrastructure.sources.customs import (
    COUNTRIES,
    COUNTRY_FORMS,
    GROUPS,
    parse_tables,
    pdf_words,
    to_points,
    vn_int,
)


def check_sums(table):
    """Groups that do not add up to their total (sub-items excluded), per block and column."""
    blocks = {}
    for r in table.rows:
        blocks.setdefault(r.country if table.form in COUNTRY_FORMS else None, []).append(r)
    out = []
    for name, rows in blocks.items():
        total = next((r for r in rows if r.kind in ("total", "country")), None)
        if total is None:
            continue
        for col in ("m_val", "ytd_val"):
            if col not in total.cells:
                continue
            s = sum(vn_int(r.cells[col]) for r in rows if r.kind == "group" and col in r.cells)
            if s != vn_int(total.cells[col]):
                out.append({"block": name, "column": col, "total": str(vn_int(total.cells[col])), "sum": str(s)})
    return out


class CustomsParseTest(unittest.TestCase):
    def test_import_month_table(self):
        t = parse_tables(t016())
        self.assertEqual((t.form, t.year, t.month, len([r for r in t.rows if r.kind == "group"])), ("016.T", 2025, 2, 54))
        points, skipped = to_points(t)
        self.assertEqual((skipped, check_sums(t)), ([], []))        # every group known, and they add up exactly
        self.assertEqual((len(points), {p.flow_code for p in points}), (112, {"M"}))
        by = {(p.commodity[1], p.period_start.month, p.dimensions.get("ytd_months"), p.dimensions.get("ownership")): p
              for p in points}
        cars = by[("CARS", 2, None, None)]
        self.assertEqual((cars.quantity, cars.quantity_unit, cars.net_weight_kg, cars.value_usd),
                         (17671, "COUNT", None, 377623242))
        maize = by[("MAIZE", 1, 2, None)]
        self.assertEqual((maize.net_weight_kg, maize.quantity, maize.value_usd), (1479367000, None, 373733777))
        self.assertEqual(by[("TOTAL", 2, None, "fdi")].value_usd, 20785119432)

    def test_import_country_table(self):
        t = parse_tables(t021())
        points, skipped = to_points(t)
        self.assertEqual((skipped, check_sums(t), len(points)), ([], [], 12))
        self.assertEqual({(p.partner[1], p.flow_code) for p in points}, {("QAT", "M"), ("THA", "M")})

    def test_change_of_more_than_1000_percent(self):
        """Printed as "3214 1753" behind the figures: not part of the unit, so the weight is kept."""
        extra = {"Hàng hóa khác": " 3229", "Khí đốt hóa lỏng": " 3214 1753"}
        rows = [(a, u and u + extra.get(a, ""), v) for a, u, v in T021]
        t = parse_tables(t021(rows=rows))
        self.assertEqual({r.unit for r in t.rows if r.kind == "group"}, {"USD", "Tấn", "Chiếc"})
        points, skipped = to_points(t)
        self.assertEqual(skipped, [])
        self.assertEqual([p.net_weight_kg for p in points if p.commodity[1] == "LPG"], [150000000, 450000000])

    def test_half_month_imports(self):
        """014.K has the layout of 013.K."""
        page = customs_page("014.K", "Sơ bộ", ["Kỳ 1 tháng 3 năm 2026", "Từ ngày 01/03/2026 đến hết ngày 15/03/2026"],
                            [("TỔNG TRỊ GIÁ", "USD", {"m_val": "100", "ytd_val": "900"}),
                             ("1 Ngô", "Tấn", {"m_qty": "7", "m_val": "100", "ytd_qty": "60", "ytd_val": "900"})], "18/03/2026")
        points, skipped = to_points(parse_tables([page]))
        self.assertEqual((skipped, {(p.flow_code, p.frequency) for p in points}, len(points)), ([], {("M", "H")}, 4))

    def test_new_import_subitem_is_reported_only(self):
        rows = T021 + [("- Ô tô chở hàng lạ", "Chiếc", {"m_val": "1"}), ("Nhóm lạ", "USD", {"m_val": "1"})]
        _, skipped = to_points(parse_tables(t021(rows=rows)))
        self.assertEqual([s["reason"] for s in skipped], ["unknown_subitem", "unknown_group"])

    def test_country_table(self):
        t = parse_tables(t020())
        self.assertEqual((t.form, t.preliminary, t.year, t.month, str(t.printed_on)), ("020.T", False, 2025, 12, "2026-05-18"))
        uae = [r for r in t.rows if r.kind == "country"][1]
        self.assertEqual(uae.label, "TIỂU VƯƠNG QUỐC ARẬP THỐNG NHẤT")
        shoes = [r for r in t.rows if r.label == "Giày dép các loại"][0]
        self.assertEqual((shoes.country, shoes.cells), (uae.label, {"ytd_val": "25.079.526"}))   # empty month cell
        points, skipped = to_points(t)
        self.assertEqual(skipped, [{"reason": "unknown_country", "country": "XỨ SỞ", "rows": 2}])
        coffee = [p for p in points if p.commodity == ("VN_CUSTOMS_GOODS", "COFFEE") and p.frequency == "Y"][0]
        self.assertEqual((coffee.partner, str(coffee.value_usd), str(coffee.net_weight_kg), coffee.dimensions,
                          str(coffee.period_start), str(coffee.period_end), coffee.is_preliminary),
                         (("ISO3166", "USA"), "506684535", "95347000", {}, "2025-01-01", "2025-12-31", False))
        self.assertIn("HOA KỲ | Cà phê | Tấn | 15.899 | 73.836.586 | 95.347 | 506.684.535", coffee.locator["quote"])
        month = [p for p in points if p.commodity == ("VN_CUSTOMS_GOODS", "COFFEE") and p.frequency == "M"][0]
        self.assertEqual((str(month.period_start), str(month.value_usd)), ("2025-12-01", "73836586"))
        self.assertEqual(len(points), 13)
        self.assertEqual(check_sums(t), [])

    def test_half_month_table(self):
        t = parse_tables(t013())
        self.assertEqual((t.form, t.half, str(t.period_from), str(t.period_to)), ("013.K", 1, "2026-03-01", "2026-03-15"))
        points, skipped = to_points(t)
        self.assertEqual(skipped, [])
        fdi = [p for p in points if p.dimensions.get("ownership") == "fdi" and "ytd_to" in p.dimensions][0]
        self.assertEqual((fdi.commodity, fdi.frequency, str(fdi.value_usd), fdi.dimensions),
                         (("HS2022", "TOTAL"), "H", "76682258756", {"ownership": "fdi", "ytd_to": "2026-03-15"}))
        wood = [p for p in points if p.commodity == ("VN_CUSTOMS_GOODS", "WOOD_PRODUCTS") and not p.dimensions][0]
        self.assertEqual((str(wood.period_start), str(wood.period_end), wood.reference_period),
                         ("2026-03-01", "2026-03-15", "2026-03-H1"))

    def test_unknown_group_is_reported(self):
        rows = T013_2026 + [("4 Hàng mới lạ", "USD", {"m_val": "1", "ytd_val": "2"})]
        _, skipped = to_points(parse_tables(t013(rows)))
        self.assertEqual([s["reason"] for s in skipped], ["unknown_group"])

    def test_names_match_migration(self):
        """Every code and country the connector can write is created by migration 0009 or 0017."""
        folder = Path(__file__).resolve().parents[2] / "db" / "migrations"
        sql = "".join((folder / f).read_text(encoding="utf-8")
                      for f in ("0009_customs_pdf_tables.sql", "0017_customs_imports.sql"))
        for code in set(GROUPS.values()) | set(COUNTRIES.values()):
            self.assertIn(f"('{code}',", sql, code)

    @unittest.skipUnless(os.environ.get("MI_SAMPLES_DIR"), "real sample files are kept outside the repo")
    def test_real_tables(self):
        d = Path(os.environ["MI_SAMPLES_DIR"])
        want = {"customs_013K_xuat_ky1_T2-2026.pdf": ("013.K", 106), "customs_013K_xuat_ky1_T3-2026.pdf": ("013.K", 120),
                "customs_015T_xuat_thang_T4-2026.pdf": ("015.T", 112),
                "customs_020T_xuat_thitruong_T12-2023_sobo.pdf": ("020.T", 2701),
                "customs_020T_xuat_thitruong_T12-2025_chinhthuc.pdf": ("020.T", 2769)}
        for name, (form, n) in want.items():
            t = parse_tables(pdf_words((d / name).read_bytes()))
            points, skipped = to_points(t)
            self.assertEqual((t.form, len(points), skipped), (form, n, []), name)
            # Customs rounds each cell, so groups may miss their total by a few dollars, never more.
            self.assertTrue(all(abs(int(c["total"]) - int(c["sum"])) <= 5 for c in check_sums(t)), name)
        t = parse_tables(pdf_words((d / "customs_015T_xuat_thang_T4-2026.pdf").read_bytes()))
        coffee = [p for p in to_points(t)[0] if p.commodity[1] == "COFFEE" and p.dimensions == {"ytd_months": 4}][0]
        self.assertEqual((str(coffee.value_usd), str(coffee.net_weight_kg)), ("3578105898", "782017000"))


if __name__ == "__main__":
    unittest.main()
