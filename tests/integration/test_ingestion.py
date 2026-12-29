"""Datasets end to end on a built database, with made-up answers of the sources (no network)."""
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import psycopg

from integration import DB_READY, approve, ingest_connection, run_dataset
from made_up_sources import T013_2026, FakeApis, customs_page, t013, t016, t020, t021
from mi.data_pipeline.application.ports.sources import Response
from mi.data_pipeline.infrastructure.sources import customs
from mi.data_pipeline.infrastructure.sources.comtrade import M49_TO_ISO3
from mi.data_pipeline.infrastructure.storage.local import LocalStore
from mi.entrypoints.settings import REGISTRY_DIR


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class RunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = LocalStore(cls.tmp.name)
        cls.apis = FakeApis()
        cls.admin = psycopg.connect()           # table owner: approves datasets in setup
        cls.conn = ingest_connection()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.admin.close()
        cls.tmp.cleanup()

    def approve(self, code):
        approve(self.admin, code)

    def go(self, code, override=None, **env):
        return run_dataset(self.conn, code, self.store, override, env, transport=self.apis, sleep=lambda s: None)

    def q(self, sql, *args):
        row = self.admin.execute(sql, args).fetchone()
        self.admin.commit()
        return row[0]

    def test_1_refuses_unapproved(self):
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual(s.state, "FAILED")
        self.assertIn("NOT_APPROVED", s.error)
        self.assertEqual(self.apis.calls, [])

    def test_2_worldbank_loads(self):
        self.approve("WB_WDI_TRADE_VN")
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual(s.state, "SUCCEEDED", s)
        self.assertEqual((s.rows_new, s.rows_revised, s.raw_new), (14, 0, 7))
        self.assertEqual(self.q("""SELECT count(*) FROM obs.indicator_observations o JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.is_latest"""), 14)
        self.assertEqual(self.q("""SELECT o.value FROM obs.indicator_observations o JOIN ref.indicators i USING (indicator_id)
                                   WHERE i.indicator_code = 'EXPORT_GS_GROWTH_WDI' AND o.period_start = '2023-01-01'
                                     AND o.is_latest"""), -2.5)
        keys = self.admin.execute("""SELECT object_key FROM ingest.raw_assets a JOIN catalog.source_datasets d
                                     USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN'""").fetchall()
        self.admin.commit()
        self.assertEqual(len(keys), 7)
        for (k,) in keys:
            self.assertTrue(self.store.exists(k), k)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)
        self.assertEqual(self.without_evidence("WB_WDI_TRADE_VN"), 0)

    def without_evidence(self, code):
        return self.q("""SELECT count(*) FROM (
            SELECT flow_id AS id, dataset_id FROM obs.trade_flows WHERE is_latest
            UNION ALL SELECT observation_id, dataset_id FROM obs.indicator_observations WHERE is_latest) n
            JOIN catalog.source_datasets d USING (dataset_id)
            WHERE d.dataset_code = %s AND NOT EXISTS
              (SELECT 1 FROM evidence.evidence_items e WHERE e.target_id = n.id)""", code)

    def test_3_rerun_changes_nothing(self):
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual((s.state, s.rows_new, s.rows_revised, s.rows_unchanged, s.raw_new),
                         ("SUCCEEDED", 0, 0, 14, 0))
        self.assertEqual(self.q("SELECT count(*) FROM evidence.evidence_items WHERE kind = 'observation'"), 14)

    def test_4_changed_value_is_a_revision(self):
        self.apis.wb["TX.VAL.MRCH.CD.WT"]["2024"] = 406e9
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual((s.state, s.rows_new, s.rows_revised), ("SUCCEEDED", 0, 1))
        self.assertEqual(self.q("""SELECT max(revision_no) FROM obs.indicator_observations o
                                   JOIN catalog.source_datasets d USING (dataset_id)
                                   WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.period_start = '2024-01-01'
                                     AND o.is_latest"""), 1)
        self.assertEqual(self.q("SELECT count(*) FROM obs.v_latest_conflicts"), 0)

    def test_5_dq_fail_rolls_back(self):
        self.apis.wb_country = "USA"                     # breaks the single_country rule
        self.apis.wb["TX.VAL.MRCH.CD.WT"]["2024"] = 407e9
        before = self.q("SELECT count(*) FROM obs.indicator_observations")
        s = self.go("WB_WDI_TRADE_VN")
        self.apis.wb_country = "VNM"
        self.assertEqual(s.state, "QUARANTINED")
        self.assertEqual(self.q("SELECT count(*) FROM obs.indicator_observations"), before)
        self.assertEqual(self.q("""SELECT count(*) FROM ingest.dq_results WHERE run_id = %s
                                   AND check_code = 'single_country' AND outcome = 'fail'""", s.run_id), 1)

    def test_6_comtrade_mirror_with_key(self):
        self.approve("UNCOMTRADE_PARTNER_MIRROR")
        s = self.go("UNCOMTRADE_PARTNER_MIRROR", COMTRADE_API_KEY="test-key-not-real")
        self.assertEqual(s.state, "QUARANTINED", s)  # reporter 999 has no ISO code: partner_code_known fails
        comtrade_calls = [(u, h) for u, h in self.apis.calls if "comtradeapi" in u and "robots" not in u]
        self.assertTrue(comtrade_calls)
        for url, headers in comtrade_calls:
            self.assertIn("/data/v1/get/C/A/HS", url)
            self.assertEqual(headers.get("Ocp-Apim-Subscription-Key"), "test-key-not-real")
            self.assertNotIn("test-key-not-real", url)
        self.assertEqual(self.q("""SELECT count(*) FROM ingest.raw_assets WHERE source_url LIKE %s""",
                                "%test-key-not-real%"), 0)
        self.assertGreater(self.q("SELECT count(*) FROM ingest.quarantine_records WHERE run_id = %s", s.run_id), 0)

    def test_7_comtrade_mirror_loads_known_reporters(self):
        orig = FakeApis.__call__

        def only_known(apis, url, headers, timeout):
            r = orig(apis, url, headers, timeout)
            if "comtradeapi" in url:
                body = json.loads(r.body)
                body["data"] = [d for d in body["data"] if d["reporterISO"]]
                return Response(url, 200, json.dumps(body).encode(), {})
            return r

        self.apis.__class__ = type("KnownOnly", (FakeApis,), {"__call__": only_known})
        try:
            s = self.go("UNCOMTRADE_PARTNER_MIRROR")
        finally:
            self.apis.__class__ = FakeApis
        self.assertEqual(s.state, "SUCCEEDED", s)
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR'""")
        years = date.today().year - 2022
        # Both flows, the same codes: what the partners bought from Viet Nam (M) and sold to it (X).
        self.assertEqual(cfg["flowCode"], ["M", "X"])
        self.assertEqual({M49_TO_ISO3[int(r)] for r in cfg["reporters"]} & {"HKG", "CAN", "USA"}, {"HKG", "CAN", "USA"})
        self.assertEqual(len(set(cfg["reporters"])), 19)
        self.assertEqual(s.rows_new + s.rows_revised + s.rows_unchanged, 2 * 2 * len(cfg["cmdCode"]) * years)
        self.assertEqual(self.q("""SELECT count(*) FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                                   WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR' AND t.is_latest
                                     AND t.flow_code = 'X'"""), 2 * len(cfg["cmdCode"]) * years)
        self.assertEqual(self.without_evidence("UNCOMTRADE_PARTNER_MIRROR"), 0)
        # Preview fallback: without a key the public preview is used.
        self.assertTrue(any("/public/v1/preview/C/A/HS" in u for u, _ in self.apis.calls))
        data_calls = [u for u, _ in self.apis.calls if "comtradeapi" in u and "/HS?" in u]
        self.assertTrue(data_calls)
        self.assertTrue(all("includeDesc=true" in u for u in data_calls), data_calls)

    def test_8_comtrade_maps_numeric_codes(self):
        """No ISO fields at all: reporters 842 and 276 are mapped from their numeric codes."""
        self.apis.comtrade_iso_off = True
        try:                                    # with a key: the preview would stop at 500 rows
            s = self.go("UNCOMTRADE_PARTNER_MIRROR", COMTRADE_API_KEY="test-key-not-real")
        finally:
            self.apis.comtrade_iso_off = False
        self.assertEqual(s.state, "QUARANTINED", s)  # 999 still has no code: partner_code_known fails
        reasons = [r for (r,) in self.admin.execute(
            "SELECT reason_code FROM ingest.quarantine_records WHERE run_id = %s", (s.run_id,)).fetchall()]
        self.admin.commit()
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR'""")
        # Only reporter 999's rows are skipped; USA and Germany were mapped.
        self.assertEqual(s.rows_skipped, 2 * len(cfg["cmdCode"]) * (date.today().year - 2022))   # both flows
        self.assertEqual(set(reasons), {"missing_iso"})

    def test_9_nothing_loaded_is_quarantined(self):
        """Every row skipped and no rule to catch it: the run must not read as a partial success."""
        self.approve("UNCOMTRADE_VN_REPORTED")
        before = self.q("SELECT count(*) FROM obs.trade_flows")
        self.apis.comtrade_only_unknown = True
        try:
            s = self.go("UNCOMTRADE_VN_REPORTED")
        finally:
            self.apis.comtrade_only_unknown = False
        self.assertEqual(s.state, "QUARANTINED", s)
        self.assertIn("NOTHING_LOADED", s.error)
        self.assertEqual(self.q("SELECT count(*) FROM obs.trade_flows"), before)
        self.assertEqual(self.q("SELECT error_code FROM ingest.ingestion_runs WHERE run_id = %s", s.run_id),
                         "NOTHING_LOADED")
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_VN_REPORTED'""")
        self.assertEqual(len(cfg["partnerCode"].split(",")), 26)
        self.assertEqual(cfg["flowCode"], ["X", "M"])
        self.assertTrue(any("partnerCode=0,842" in u for u, _ in self.apis.calls))

    def test_9z_nso_monthly_report(self):
        self.approve("VN_NSO_SOCIOECON_MONTHLY")
        s = self.go("VN_NSO_SOCIOECON_MONTHLY")
        self.assertIn(s.state, ("SUCCEEDED", "PARTIAL_SUCCESS"), s)
        self.assertEqual((s.records_fetched, s.rows_new), (2, 32), s)   # 2 newest reports x (10 trade + 6 services)
        nov = """SELECT t.trade_value_usd FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                 WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest AND t.flow_code = 'X'
                   AND t.period_start = '2026-11-01' AND t.dimensions = '{}'::jsonb"""
        self.assertEqual(str(self.q(nov)), "65320000000.00")
        self.assertEqual(self.q("""SELECT count(*) FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                                   WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest
                                     AND NOT t.is_preliminary"""), 0)
        self.assertEqual(self.q("""SELECT count(*) FROM evidence.evidence_items e JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY'
                                     AND e.kind = 'trade_flow' AND e.quote_excerpt LIKE %s""", "%tỷ USD%"), 20)
        self.assertEqual(self.q("""SELECT count(*) FROM obs.dataset_releases r JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY'
                                     AND r.release_date = '2026-12-03' AND r.reference_period = '2026-11'"""), 1)
        # Same pages again: nothing new. A changed November figure: one revision, one new quote.
        s = self.go("VN_NSO_SOCIOECON_MONTHLY")
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 0, 32), s)
        self.apis.nso_nov_export = "65,40"
        s = self.go("VN_NSO_SOCIOECON_MONTHLY")
        self.apis.nso_nov_export = "65,32"
        self.assertEqual((s.rows_new, s.rows_revised), (0, 1), s)
        self.assertEqual(str(self.q(nov)), "65400000000.00")
        rows = self.conn.execute("""SELECT i.indicator_code, o.period_start::text, o.value FROM obs.indicator_observations o
                                    JOIN ref.indicators i USING (indicator_id) JOIN catalog.source_datasets d USING (dataset_id)
                                    WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND o.is_latest
                                      AND o.period_end = '2026-11-30' ORDER BY 1, 2""").fetchall()
        self.assertEqual([(code, start, float(value)) for code, start, value in rows], [
            ("FREIGHT_TONNES", "2026-01-01", 2_500_800_000), ("FREIGHT_TONNES", "2026-11-01", 250_300_000),
            ("RETAIL_SERVICES_GROWTH", "2026-01-01", 10.1), ("RETAIL_SERVICES_GROWTH", "2026-11-01", 12.5),
            ("RETAIL_SERVICES_REVENUE", "2026-01-01", 6_100_000), ("RETAIL_SERVICES_REVENUE", "2026-11-01", 600_500)])

    def test_9_figures_copied_by_hand(self):
        """The file of the registry, twice: every figure once, each with its page and its sentence."""
        file = {"files": [str(REGISTRY_DIR / "sector_figures.yaml")]}
        self.approve("VN_ECOMMERCE_FIGURES")
        s = self.go("VN_ECOMMERCE_FIGURES", override=file)
        self.assertEqual((s.state, s.records_fetched, s.rows_skipped), ("SUCCEEDED", 6, 0), s)
        self.assertEqual(self.go("VN_ECOMMERCE_FIGURES", override=file).rows_unchanged, s.rows_new)
        url, quote = self.conn.execute(
            """SELECT e.source_url, e.locator->>'quote' FROM evidence.evidence_items e
               JOIN obs.indicator_observations o ON o.observation_id = e.target_id JOIN ref.indicators i USING (indicator_id)
               WHERE i.indicator_code = 'ECOM_B2C_SHARE' AND o.period_start = '2025-01-01'""").fetchone()
        self.assertIn("congthuong.vn", url)
        self.assertIn("11%", quote)

    def customs(self, code, tables, urls=None):
        """Run a Customs dataset on made-up tables written as files (the PDF reading is replaced)."""
        files = []
        for i, pages in enumerate(tables):
            f = Path(self.tmp.name) / f"{code}_{len(os.listdir(self.tmp.name))}_{i}.pdf"
            f.write_text(json.dumps(pages), encoding="utf-8")
            files.append(str(f))
        with mock.patch.object(customs, "pdf_words", lambda payload: json.loads(payload.decode("utf-8"))):
            return self.go(code, {"files": files, "source_urls": urls or []})

    def test_9zz_customs_tables(self):
        self.approve("VN_CUSTOMS_TRADE_MONTHLY")
        self.approve("VN_CUSTOMS_TRADE_HALFMONTH")
        url = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/2025-T12T-5X(VN-CT).pdf"
        latest = """SELECT {} FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                    JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
                    WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND g.code = 'USA'
                      AND c.code = 'COFFEE' AND t.frequency = 'Y' AND t.period_start = '2024-01-01'"""
        # 2024: the export loader test already put made-up 2023 and 2025 values in this dataset.
        # The half-month table goes to the half-month set only.
        s = self.customs("VN_CUSTOMS_TRADE_MONTHLY", [t020("Sơ bộ", 2024), t013()], [url, url])
        self.assertEqual((s.state, s.records_fetched, s.rows_new), ("PARTIAL_SUCCESS", 1, 13), s)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)
        self.assertEqual(self.q(latest.format("t.is_preliminary")), True)
        self.assertEqual(self.q("""SELECT count(*) FROM obs.dataset_releases r JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY'
                                     AND r.release_date = '2026-05-18' AND r.reference_period = '2024-12'"""), 1)
        # The official table with the same numbers replaces every preliminary value.
        s = self.customs("VN_CUSTOMS_TRADE_MONTHLY", [t020(year=2024)])
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 13, 0), s)
        self.assertEqual(self.q(latest.format("t.is_preliminary")), False)
        self.assertEqual(str(self.q(latest.format("t.net_weight_kg"))), "95347000.000")
        # A preliminary table read again later never replaces official figures.
        s = self.customs("VN_CUSTOMS_TRADE_MONTHLY", [t020("Sơ bộ", 2024)])
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 0, 13), s)
        self.assertEqual(self.q("""SELECT count(*) FROM evidence.evidence_items e JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY'
                                     AND e.quote_excerpt LIKE %s""", "%HOA KỲ | Cà phê%"), 4)
        # Half month: groups and total; a group Customs adds later stops the run until it is mapped.
        s = self.customs("VN_CUSTOMS_TRADE_HALFMONTH", [t020(), t013()])
        self.assertEqual((s.state, s.records_fetched, s.rows_new), ("SUCCEEDED", 1, 12), s)
        self.assertEqual({c["check_code"]: c["outcome"] for c in s.checks}.get("groups_le_total"), "pass")
        s = self.customs("VN_CUSTOMS_TRADE_HALFMONTH",
                         [t013(T013_2026 + [("4 Hàng mới lạ", "USD", {"m_val": "1", "ytd_val": "2"})])])
        self.assertEqual(s.state, "QUARANTINED", s)
        self.assertIn("unmapped_group", s.error)
        # Groups that add up to more than the total are flagged, and the load stays.
        too_big = [r if r[0] != "3 Hàng hóa khác" else (r[0], r[1], {"m_val": "29.399.996.626",
                                                                         "ytd_val": "91.555.653.579"})
                   for r in T013_2026]
        s = self.customs("VN_CUSTOMS_TRADE_HALFMONTH", [t013(too_big)])
        self.assertEqual(s.state, "SUCCEEDED", s)
        self.assertEqual({c["check_code"]: c["outcome"] for c in s.checks}["groups_le_total"], "warn")

    def test_9zzz_customs_imports(self):
        self.approve("VN_CUSTOMS_TRADE_MONTHLY")
        ds = "VN_CUSTOMS_TRADE_MONTHLY"
        s = self.customs(ds, [t016(), t021()])
        self.assertEqual((s.state, s.records_fetched, s.rows_new, s.rows_skipped), ("SUCCEEDED", 2, 124, 0), s)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)
        got = """SELECT {} FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                 JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
                 WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND t.flow_code = 'M'
                   AND c.code = 'CARS' AND g.code = 'THA' AND t.dimensions = '{{}}' AND t.period_start = '2025-02-01'"""
        self.assertEqual(self.q(got.format("t.qty::int || t.qty_unit_code")), "7731COUNT")
        # Exports of the same month and partner are a separate block: large exports never hide or cause a warning.
        exports = [("THÁI LAN", None, {"m_val": "50.000.000"}), ("Hàng hóa khác", "USD", {"m_val": "50.000.000"})]
        s = self.customs(ds, [[customs_page("020.T", "Sơ bộ", ["Tháng 2 năm 2025"], exports, "10/03/2025")]])
        self.assertEqual({c["check_code"]: c["outcome"] for c in s.checks}["groups_le_total"], "pass", s.checks)
        # The same tables again change nothing; the official one replaces the preliminary one.
        s = self.customs(ds, [t016(), t021()])
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 0, 124), s)
        s = self.customs(ds, [t021("Chính thức")])
        self.assertEqual((s.rows_new, s.rows_revised), (0, 12), s)


if __name__ == "__main__":
    unittest.main()
