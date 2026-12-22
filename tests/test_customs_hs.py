"""Customs commodity groups and the HS codes they cover (migration 0013). Draft by Claude, 2026-12-22.

Needs PGDATABASE (a built database) and psycopg, like the other database tests.
"""
from __future__ import annotations

import os
import unittest

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

DB_READY = psycopg is not None and bool(os.environ.get("PGDATABASE"))


@unittest.skipUnless(DB_READY, "needs PGDATABASE and psycopg")
class CustomsGroupHsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg.connect(autocommit=True)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def groups(self, hs: str) -> set[tuple[str, str]]:
        rows = self.conn.execute("SELECT group_code, match FROM ref.customs_groups_for_hs(%s)", (hs,)).fetchall()
        return set(rows)

    def test_brief_groups(self):
        self.assertEqual(self.groups("090111"), {("COFFEE", "full")})
        self.assertEqual(self.groups("210111"), {("COFFEE", "full")})
        self.assertEqual(self.groups("210120"), set())            # tea extracts are not coffee
        self.assertEqual(self.groups("030617"), {("SEAFOOD", "full")})
        self.assertEqual(self.groups("160520"), {("SEAFOOD", "full")})
        self.assertEqual(self.groups("210390"), {("SEAFOOD", "partial")})
        self.assertEqual(self.groups("620342"), {("TEXTILES", "full")})
        self.assertEqual(self.groups("520812"), {("TEXTILES", "full"), ("FABRICS", "full")})

    def test_textile_neighbours(self):
        self.assertEqual(self.groups("590210"), {("TECHNICAL_FABRICS", "full")})
        self.assertEqual(self.groups("630510"), {("OTHER_MADE_UP_TEXTILES", "full")})
        self.assertEqual(self.groups("6217"), {("TEXTILE_LEATHER_INPUTS", "full")})
        self.assertEqual(self.groups("520511"), {("YARN_FIBRES", "full")})

    def test_no_code_in_two_top_groups(self):
        n = self.conn.execute("""
            SELECT count(*) FROM ref.customs_group_hs a
            JOIN ref.classification_codes ca ON ca.class_id = a.group_class_id AND ca.level = 1
            JOIN ref.customs_group_hs b ON b.group_class_id <> a.group_class_id
                                       AND (b.hs_prefix LIKE a.hs_prefix || '%' OR a.hs_prefix LIKE b.hs_prefix || '%')
            JOIN ref.classification_codes cb ON cb.class_id = b.group_class_id AND cb.level = 1""").fetchone()[0]
        self.assertEqual(n, 0)

    def test_fabrics_inside_textiles(self):
        n = self.conn.execute("""
            SELECT count(*) FROM ref.customs_group_hs f
            JOIN ref.classification_codes c ON c.class_id = f.group_class_id AND c.code = 'FABRICS'
            WHERE NOT EXISTS (SELECT 1 FROM ref.customs_group_hs t
                              JOIN ref.classification_codes ct ON ct.class_id = t.group_class_id AND ct.code = 'TEXTILES'
                              WHERE t.hs_prefix = f.hs_prefix)""").fetchone()[0]
        self.assertEqual(n, 0)

    def test_coffee_crosswalk(self):
        codes = {r[0] for r in self.conn.execute("""
            SELECT b.code FROM ref.classification_crosswalk x
            JOIN ref.classification_codes a ON a.class_id = x.from_class_id
            JOIN ref.classification_codes b ON b.class_id = x.to_class_id
            WHERE a.system_code = 'VN_CUSTOMS_GOODS' AND a.code = 'COFFEE'""")}
        self.assertEqual(codes, {"0901", "210111", "210112"})

    def test_comtrade_asks_for_group_codes(self):
        rows = self.conn.execute("""
            SELECT d.dataset_code, c.config->'cmdCode' FROM catalog.connector_configs c
            JOIN catalog.source_datasets d USING (dataset_id)
            WHERE d.dataset_code IN ('UNCOMTRADE_VN_REPORTED', 'UNCOMTRADE_PARTNER_MIRROR')""").fetchall()
        self.assertEqual(len(rows), 2)
        want = {r[0] for r in self.conn.execute("""
            SELECT cmd_code FROM ref.v_customs_group_comtrade_codes
            WHERE group_code IN ('COFFEE', 'SEAFOOD', 'TEXTILES') AND cmd_code IS NOT NULL""")}
        self.assertIn("611710", want)                      # 61171 asked for as its HS6 line
        self.assertNotIn("21039012", want)                 # 8-digit lines cannot be asked for
        for code, cmd in rows:
            self.assertEqual(len(cmd), len(set(cmd)), code)
            self.assertTrue(want <= set(cmd), (code, sorted(want - set(cmd))))
            self.assertIn("2101", cmd)                     # earlier codes stay
        missing = self.conn.execute("""
            SELECT count(*) FROM ref.v_customs_group_comtrade_codes v
            WHERE v.cmd_code IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM ref.classification_codes h WHERE h.system_code = 'HS2022' AND h.code = v.cmd_code)
              AND v.group_code IN ('COFFEE', 'SEAFOOD', 'TEXTILES')""").fetchone()[0]
        self.assertEqual(missing, 0)                       # the loader would skip unknown codes

    def test_group_view_reads(self):
        self.conn.execute("SELECT * FROM obs.v_comtrade_by_customs_group LIMIT 1").fetchall()


if __name__ == "__main__":
    unittest.main()
