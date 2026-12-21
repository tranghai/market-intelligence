"""End-to-end runner tests on a built database, with recorded-style API answers (no network).
Draft by Claude, 2026-12-21. Needs PGDATABASE pointing at a database built by db/build_db.sh,
run after the export loader test; skipped when psycopg or PGDATABASE is missing.
The numbers below are made up; only the response shapes follow the real APIs."""
import json
import os
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import psycopg
except ImportError:  # local runs without the tools installed
    psycopg = None

from mi.connectors.contract import AccessPolicy  # noqa: E402
from mi.ingest.http import FetchFailed, PoliteFetcher, PolicyBlocked, Response  # noqa: E402
from mi.ingest.storage import LocalStore  # noqa: E402

DB_READY = psycopg is not None and bool(os.environ.get("PGDATABASE"))


class FakeApis:
    """Answers World Bank and Comtrade URLs like the real services, from small made-up tables."""

    def __init__(self):
        self.wb = {"TX.VAL.MRCH.CD.WT": {"2023": 354e9, "2024": 405e9, "2022": None},
                   "TM.VAL.MRCH.CD.WT": {"2023": 326e9, "2024": 380e9}}
        self.wb_country = "VNM"
        self.comtrade_iso_off = False
        self.comtrade_only_unknown = False
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, headers))
        u = urllib.parse.urlsplit(url)
        if u.path == "/robots.txt":
            raise FetchFailed(url, 404, "not found")
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.hostname == "api.worldbank.org":
            code = u.path.rsplit("/", 1)[-1]
            rows = [{"indicator": {"id": code, "value": code}, "country": {"id": "VN", "value": "Viet Nam"},
                     "countryiso3code": self.wb_country, "date": y, "value": v, "unit": "", "obs_status": "",
                     "decimal": 0} for y, v in self.wb[code].items()]
            meta = {"page": 1, "pages": 1, "per_page": 1000, "lastupdated": "2026-12-16", "total": len(rows)}
            return Response(url, 200, json.dumps([meta, rows]).encode(), {})
        if u.hostname == "comtradeapi.un.org":
            period = q["period"]
            data = []
            for rep_code, rep_iso in (("842", "USA"), ("276", "DEU"), ("999", None)):
                for cmd in q["cmdCode"].split(","):
                    data.append({"reporterCode": int(rep_code), "reporterISO": rep_iso, "partnerCode": 704,
                                 "partnerISO": "VNM", "flowCode": q["flowCode"], "cmdCode": cmd, "period": period,
                                 "primaryValue": 1000000.0 + int(period) + len(cmd), "netWgt": 5000.0,
                                 "customsCode": "C00", "motCode": 0, "partner2Code": 0})
            # A breakdown row that must be ignored (not the C00 total).
            data.append({**data[0], "customsCode": "C01", "primaryValue": 1.0})
            if q.get("includeDesc") != "true":   # like the real API: no ISO codes without descriptions
                for d in data:
                    d["reporterISO"] = d["partnerISO"] = None
            if self.comtrade_iso_off:            # ISO fields missing anyway: the connector maps M49 codes
                for d in data:
                    d["reporterISO"] = d["partnerISO"] = None
            if self.comtrade_only_unknown:
                data = [d for d in data if d["reporterCode"] == 999]
            return Response(url, 200, json.dumps({"elements": len(data), "count": len(data), "data": data}).encode(), {})
        raise FetchFailed(url, 404, "unexpected url in test")


class PoliteFetcherTest(unittest.TestCase):
    def policy(self, **kw):
        return AccessPolicy(allow_domains=("api.worldbank.org",), respect_robots=False, min_interval_s=0, **kw)

    def test_blocks_other_domains_and_http(self):
        f = PoliteFetcher(self.policy(), transport=FakeApis(), sleep=lambda s: None)
        with self.assertRaises(PolicyBlocked):
            f.get("https://example.com/x")
        with self.assertRaises(PolicyBlocked):
            f.get("http://api.worldbank.org/v2/x")

    def test_daily_quota(self):
        f = PoliteFetcher(self.policy(daily_quota=1), transport=FakeApis(), used_today=1, sleep=lambda s: None)
        with self.assertRaises(PolicyBlocked):
            f.get("https://api.worldbank.org/v2/country/VNM/indicator/TX.VAL.MRCH.CD.WT?format=json")

    def test_retries_429(self):
        calls = []

        def flaky(url, headers, timeout):
            calls.append(url)
            if len(calls) == 1:
                raise FetchFailed(url, 429, "slow down")
            return Response(url, 200, b"[]", {})

        f = PoliteFetcher(self.policy(), transport=flaky, sleep=lambda s: None)
        self.assertEqual(f.get("https://api.worldbank.org/v2/x").status, 200)
        self.assertEqual(len(calls), 2)


class ComtradeParseTest(unittest.TestCase):
    def parse(self, rows):
        from datetime import date, datetime, timezone
        from mi.connectors.comtrade import PreviewConnector
        from mi.connectors.contract import RawRecord, Release
        rec = RawRecord(source_url="https://comtradeapi.un.org/x", fetched_at=datetime.now(timezone.utc),
                        content_type="application/json", payload=json.dumps({"data": rows}).encode(),
                        file_name="x.json", http_status=200, release=Release(date.today(), "2023"),
                        meta={"period": 2023, "preview": True, "max_records": 500})
        return PreviewConnector().parse(rec)

    def row(self, **kw):
        base = {"reporterCode": 704, "reporterISO": None, "partnerCode": 699, "partnerISO": None,
                "flowCode": "X", "cmdCode": "0901", "period": "2023", "primaryValue": 10.0,
                "customsCode": "C00", "motCode": 0, "partner2Code": 0}
        return {**base, **kw}

    def test_numeric_codes_map_to_iso(self):
        b = self.parse([self.row(), self.row(partnerCode=0), self.row(partnerCode=490),
                        self.row(partnerISO="S19", partnerCode=490), self.row(partnerCode=999)])
        self.assertEqual([t.partner for t in b.trades],
                         [("ISO3166", "IND"), ("MI_AGG", "WLD"), ("ISO3166", "TWN"), ("ISO3166", "TWN")])
        self.assertEqual({t.reporter for t in b.trades}, {("ISO3166", "VNM")})
        self.assertEqual([x["reason"] for x in b.skipped], ["missing_iso"])

    def test_iso_field_wins(self):
        b = self.parse([self.row(reporterISO="VNM", partnerISO="USA", partnerCode=842)])
        self.assertEqual(b.trades[0].partner, ("ISO3166", "USA"))


@unittest.skipUnless(DB_READY, "needs psycopg and PGDATABASE (a built database)")
class RunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from mi.ingest.runner import run_dataset
        cls.run_dataset = staticmethod(run_dataset)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = LocalStore(cls.tmp.name)
        cls.apis = FakeApis()
        cls.admin = psycopg.connect()           # table owner: approves datasets in setup
        cls.conn = psycopg.connect()
        cls.conn.execute("SET ROLE mi_ingest")  # the runner works with ingest rights only
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.admin.close()
        cls.tmp.cleanup()

    def approve(self, code):
        a = self.admin
        a.execute("INSERT INTO core.app_users (email, display_name) VALUES ('ingest-test@example.invalid', 'test') "
                  "ON CONFLICT (email) DO NOTHING")
        a.execute("""SELECT catalog.approve_dataset(%s, (SELECT user_id FROM core.app_users
                     WHERE email = 'ingest-test@example.invalid'), 'APPROVED', 'https://example.invalid/terms', 'test')""",
                  (code,))
        a.commit()

    def go(self, code):
        return self.run_dataset(self.conn, code, self.store, transport=self.apis, sleep=lambda s: None)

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
        self.assertEqual((s.rows_new, s.rows_revised, s.raw_new), (4, 0, 2))
        self.assertEqual(self.q("""SELECT count(*) FROM obs.indicator_observations o JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.is_latest"""), 4)
        keys = self.admin.execute("""SELECT object_key FROM ingest.raw_assets a JOIN catalog.source_datasets d
                                     USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN'""").fetchall()
        self.admin.commit()
        self.assertEqual(len(keys), 2)
        for (k,) in keys:
            self.assertTrue(self.store.exists(k), k)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)

    def test_3_rerun_changes_nothing(self):
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual((s.state, s.rows_new, s.rows_revised, s.rows_unchanged, s.raw_new),
                         ("SUCCEEDED", 0, 0, 4, 0))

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
        os.environ["COMTRADE_API_KEY"] = "test-key-not-real"
        try:
            s = self.go("UNCOMTRADE_PARTNER_MIRROR")
        finally:
            del os.environ["COMTRADE_API_KEY"]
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
        from datetime import date
        years = date.today().year - 2022
        self.assertEqual(s.rows_new + s.rows_revised + s.rows_unchanged, 2 * len(cfg["cmdCode"]) * years)
        # Preview fallback: without a key the public preview is used.
        self.assertTrue(any("/public/v1/preview/C/A/HS" in u for u, _ in self.apis.calls))
        data_calls = [u for u, _ in self.apis.calls if "comtradeapi" in u and "/HS?" in u]
        self.assertTrue(data_calls)
        self.assertTrue(all("includeDesc=true" in u for u in data_calls), data_calls)

    def test_8_comtrade_maps_numeric_codes(self):
        """No ISO fields at all: reporters 842 and 276 are mapped from their numeric codes."""
        self.apis.comtrade_iso_off = True
        try:
            s = self.go("UNCOMTRADE_PARTNER_MIRROR")
        finally:
            self.apis.comtrade_iso_off = False
        self.assertEqual(s.state, "QUARANTINED", s)  # 999 still has no code: partner_code_known fails
        reasons = [r for (r,) in self.admin.execute(
            "SELECT reason_code FROM ingest.quarantine_records WHERE run_id = %s", (s.run_id,)).fetchall()]
        self.admin.commit()
        from datetime import date
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR'""")
        # Only reporter 999's rows are skipped; USA and Germany were mapped.
        self.assertEqual(len(reasons), len(cfg["cmdCode"]) * (date.today().year - 2022))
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
        self.assertEqual(len(cfg["partnerCode"].split(",")), 20)
        self.assertTrue(any("partnerCode=0%2C842" in u for u, _ in self.apis.calls))


if __name__ == "__main__":
    unittest.main()
