"""Retrieval Gateway tools on a built database, run as mi_app. Draft by Claude, 2026-12-22.
Needs PGDATABASE (built, after the export loader test, whose made-up 2023 and 2025 values it reads)
and psycopg; search_documents also needs qdrant-client; the MCP round trip needs mcp 1.x."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import psycopg
except ImportError:
    psycopg = None
try:
    import qdrant_client
except ImportError:
    qdrant_client = None
try:
    from mcp.server.fastmcp import FastMCP  # noqa: F401  (mcp 1.x)
    from mcp.shared.memory import create_connected_server_and_client_session
except Exception:
    create_connected_server_and_client_session = None

DB_READY = psycopg is not None and bool(os.environ.get("PGDATABASE"))

LAW = """Chương I
Điều 1. Phạm vi
Văn bản thử nghiệm cho cổng truy xuất.
Chương II
Điều 2. Hạt tiêu
Hạt tiêu được coi là có xuất xứ thuần túy khi được trồng và thu hái tại lãnh thổ của một Bên ký kết, theo quy định của văn bản thử nghiệm này.
"""

OLD_LAW = """BỘ THỬ NGHIỆM
Số: 99/2020/TT-BCT
Chương I
Điều 1. Phạm vi
Văn bản cũ, đã bị bãi bỏ, dùng để thử ngày hiệu lực.
Điều 2. Quế
Quế được coi là có xuất xứ thuần túy khi được trồng và thu hái tại lãnh thổ của một Bên, theo văn bản cũ này.
"""
REGISTER = [
    {"doc_number": "99/2020/TT-BCT", "title": "Văn bản cũ thử nghiệm", "agreement": "TEST",
     "issuer": "Bộ Công Thương",
     "effective_from": __import__("datetime").date(2020, 8, 1)},
    {"doc_number": "98/2026/TT-BCT", "title": "Văn bản mới thử nghiệm", "agreement": "TEST",
     "effective_from": __import__("datetime").date(2026, 5, 10),
     "relations": [{"relation": "repeals", "to_doc": "99/2020/TT-BCT"}]},
]


@unittest.skipUnless(DB_READY, "needs psycopg and PGDATABASE (a built database)")
class GatewayToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["MI_EMBEDDER"] = "hash"
        cls.tmp = tempfile.TemporaryDirectory()
        cls.admin = psycopg.connect()
        a = cls.admin
        a.execute("INSERT INTO core.app_users (email, display_name) VALUES ('ingest-test@example.invalid', 'test') "
                  "ON CONFLICT (email) DO NOTHING")
        for code in ("VN_CUSTOMS_TRADE_MONTHLY", "VN_LEGAL_FTA_TEXTS"):
            a.execute("""SELECT catalog.approve_dataset(%s, (SELECT user_id FROM core.app_users
                         WHERE email = 'ingest-test@example.invalid'), 'APPROVED', 'https://example.invalid/terms', 'test')""",
                      (code,))
        a.commit()
        # A document of our own, loaded as the ingest role does.
        from mi.ingest.runner import run_dataset
        from mi.ingest.storage import LocalStore
        ingest = psycopg.connect()
        ingest.execute("SET ROLE mi_ingest")
        ingest.commit()
        f = Path(cls.tmp.name) / "Van ban cong truy xuat.txt"
        f.write_text(LAW, encoding="utf-8")
        old = Path(cls.tmp.name) / "Van ban cu.txt"
        old.write_text(OLD_LAW, encoding="utf-8")
        s = run_dataset(ingest, "VN_LEGAL_FTA_TEXTS", LocalStore(cls.tmp.name),
                        config_override={"files": [str(f), str(old)],
                                         "source_urls": ["https://vbpl.vn/test/gateway", "https://vbpl.vn/test/old"]})
        assert s.state == "SUCCEEDED", s
        from mi.docs.legal_register import DEFAULT_FILE, load, read
        load(ingest, REGISTER + read(DEFAULT_FILE))
        ingest.commit()
        cls.ingest = ingest
        cls.conn = psycopg.connect(autocommit=True)
        cls.conn.execute("SET ROLE mi_app")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.ingest.close()
        cls.admin.close()
        cls.tmp.cleanup()

    def test_list_datasets_only_usable(self):
        from mi.gateway.tools import list_datasets
        codes = {d["dataset_code"]: d for d in list_datasets(self.conn)}
        self.assertIn("VN_CUSTOMS_TRADE_MONTHLY", codes)
        self.assertNotIn("VN_NSO_TRADE_ANNUAL", codes)          # still pending review
        self.assertEqual(codes["VN_LEGAL_FTA_TEXTS"]["excerpt_max_chars"], 1000)
        self.assertGreaterEqual(codes["VN_LEGAL_FTA_TEXTS"]["documents"], 1)
        self.assertEqual(list_datasets(self.conn, "no such topic"), [])
        self.assertIn("VN_LEGAL_FTA_TEXTS", [d["dataset_code"] for d in list_datasets(self.conn, "FTA")])

    def test_query_trade(self):
        from mi.gateway.tools import query_metric
        res = query_metric(self.conn, "trade", partner="usa", commodity="TOTAL", frequency="Y",
                           period_from="2025-01-01", dataset="VN_CUSTOMS_TRADE_MONTHLY")
        self.assertEqual(res["row_count"], 1, res)
        row = res["rows"][0]
        self.assertEqual((row["partner"], row["value_usd"], row["period_start"], row["is_preliminary"]),
                         ("USA", 2000000, "2025-01-01", False))
        self.assertIn("FOB", res["note"])
        self.assertEqual((row["reporter"], row["partner_name"]), ("VNM", "Hoa Kỳ"))
        from mi.gateway.tools import get_evidence
        ev = get_evidence(self.conn, row["evidence_id"])         # a baseline figure can be cited
        self.assertEqual((ev["kind"], ev["target"]["value_usd"], ev["quote_excerpt"], ev["citation_hop"]),
                         ("trade_flow", 2000000, None, 1))
        self.assertIn("020.T", ev["citation"])
        self.assertTrue(ev["citation"].startswith("Cục Hải quan, "), ev["citation"])
        self.assertEqual(ev["origin_publisher"], "Cục Hải quan")
        mirror = query_metric(self.conn, "trade", reporter="usa", partner="VNM", flow="M")
        self.assertTrue(all(r["reporter"] == "USA" for r in mirror["rows"]), mirror)
        none = query_metric(self.conn, "trade", partner="USA", commodity="TOTAL", dimensions={"ytd_months": 4})
        self.assertEqual(none["rows"], [])
        cut = query_metric(self.conn, "trade", dimensions="any", limit=1)
        self.assertEqual(cut["row_count"], 1)

    def test_search_and_evidence(self):
        if qdrant_client is None:
            self.skipTest("qdrant-client not installed")
        from qdrant_client import QdrantClient, models

        from mi.docs.embed import DENSE_SIZE, HashEmbedder
        from mi.docs.index import process
        from mi.gateway.tools import get_evidence, search_documents
        client = QdrantClient(":memory:")
        client.create_collection("mi_chunks_v1",
                                 vectors_config={"dense": models.VectorParams(size=DENSE_SIZE, distance=models.Distance.COSINE)},
                                 sparse_vectors_config={"sparse": models.SparseVectorParams()})
        self.assertEqual(process(self.ingest, client, "mi_chunks_v1", HashEmbedder())["failed"], 0)
        hits = search_documents(self.conn, client, "mi_chunks_v1", HashEmbedder(), "hạt tiêu xuất xứ thuần túy", k=3,
                                dataset="VN_LEGAL_FTA_TEXTS")
        top = [h for h in hits if h["url"] == "https://vbpl.vn/test/gateway"][0]
        self.assertIn("Hạt tiêu", top["text"])
        self.assertTrue(top["may_quote"])
        ev = get_evidence(self.conn, top["evidence_id"])
        self.assertEqual((ev["kind"], ev["source_url"], ev["target"]["title"]),
                         ("chunk", "https://vbpl.vn/test/gateway", "Van ban cong truy xuat"))
        self.assertIn("https://vbpl.vn/test/gateway", ev["citation"])
        self.assertIsNone(get_evidence(self.conn, "not-an-id"))
        self.__class__.qdrant = client

        # Legal validity: the old text is repealed from 2026-05-10.
        q = "quế xuất xứ thuần túy"
        urls = lambda hits: {h["url"]: h for h in hits}  # noqa: E731
        now = urls(search_documents(self.conn, client, "mi_chunks_v1", HashEmbedder(), q, k=5,
                                    dataset="VN_LEGAL_FTA_TEXTS", as_of="2026-12-22"))
        self.assertNotIn("https://vbpl.vn/test/old", now)
        self.assertEqual(now["https://vbpl.vn/test/gateway"]["legal_status"], None)   # no number: not a register text
        kept = urls(search_documents(self.conn, client, "mi_chunks_v1", HashEmbedder(), q, k=5,
                                     dataset="VN_LEGAL_FTA_TEXTS", as_of="2026-12-22", include_expired=True))
        old = kept["https://vbpl.vn/test/old"]
        self.assertEqual((old["doc_number"], old["legal_status"], old["in_force_until"], old["repealed_by"]),
                         ("99/2020/TT-BCT", "expired", "2026-05-10", ["98/2026/TT-BCT"]))
        then = urls(search_documents(self.conn, client, "mi_chunks_v1", HashEmbedder(), q, k=5,
                                     dataset="VN_LEGAL_FTA_TEXTS", as_of="2025-01-01"))
        self.assertEqual(then["https://vbpl.vn/test/old"]["legal_status"], "in_force")
        ev = get_evidence(self.conn, old["evidence_id"])
        self.assertEqual((ev["target"]["doc_number"], ev["target"]["legal_status_today"]), ("99/2020/TT-BCT", "expired"))
        self.assertIn("số 99/2020/TT-BCT", ev["citation"])
        self.assertTrue(ev["citation"].startswith("Bộ Công Thương, "), ev["citation"])

    def test_z_agreements_and_related(self):
        """After test_search_and_evidence, whose Qdrant it adds to."""
        if qdrant_client is None:
            self.skipTest("qdrant-client not installed")
        from mi.docs.embed import HashEmbedder
        from mi.docs.index import process
        from mi.gateway.tools import get_evidence, search_documents
        from mi.ingest.runner import run_dataset
        from mi.ingest.storage import LocalStore
        rule = "Điều 9. Cộng gộp\nCộng gộp xuất xứ: nguyên liệu của Bên này dùng tại Bên kia được coi là có xuất xứ. "
        files = []
        for name, num, extra in (("EVFTA_14-2026_TT-BCT", "14/2026", "cộng gộp xuất xứ " * 6), ("RCEP_05-2022_TT-BCT", "05/2022", ""),
                                 ("CPTPP_03-2019_TT-BCT", "03/2019", ""), ("CPTPP_06-2020_TT-BCT", "06/2020", None)):
            f = Path(self.tmp.name) / f"{name}.txt"
            body = "Điều 1. Sửa đổi\nThay thế mẫu chứng nhận." if extra is None else rule + extra
            f.write_text(f"Số: {num}/TT-BCT\n{body}\n", encoding="utf-8")
            files.append(str(f))
        s = run_dataset(self.ingest, "VN_LEGAL_FTA_TEXTS", LocalStore(self.tmp.name), config_override={"files": files})
        self.assertEqual(s.state, "SUCCEEDED", s)
        client = self.__class__.qdrant
        self.assertEqual(process(self.ingest, client, "mi_chunks_v1", HashEmbedder())["failed"], 0)

        def ask(q, **kw):
            return search_documents(self.conn, client, "mi_chunks_v1", HashEmbedder(), q, as_of="2026-12-22", **kw)
        nums = lambda hits: [h["doc_number"] for h in hits]  # noqa: E731
        self.assertEqual(set(nums(ask("cộng gộp xuất xứ trong RCEP", k=5))), {"05/2022/TT-BCT"})
        self.assertEqual(set(nums(ask("cộng gộp xuất xứ", k=5, agreement="evfta"))), {"14/2026/TT-BCT"})
        four = ask("So sánh cộng gộp trong EVFTA, CPTPP và RCEP", k=3)
        self.assertEqual(set(nums(four[:3])), {"14/2026/TT-BCT", "03/2019/TT-BCT", "05/2022/TT-BCT"})
        one = ask("cộng gộp xuất xứ theo CPTPP", k=1)
        self.assertEqual([(h["doc_number"], h["related"]) for h in one],
                         [("03/2019/TT-BCT", None), ("06/2020/TT-BCT", "amends 03/2019/TT-BCT")])
        back = ask("Thay thế mẫu chứng nhận sửa đổi", k=1, agreement="CPTPP")
        self.assertEqual([(h["doc_number"], h["related"]) for h in back],
                         [("06/2020/TT-BCT", None), ("03/2019/TT-BCT", "amended by 06/2020/TT-BCT")])
        before = search_documents(self.conn, client, "mi_chunks_v1", HashEmbedder(), "cộng gộp xuất xứ theo CPTPP", k=1,
                                  as_of="2019-06-01")             # 06/2020 not in force yet
        self.assertEqual(nums(before), ["03/2019/TT-BCT"])
        self.assertTrue(ask("cộng gộp theo UKVFTA", k=2))         # nothing loaded for it: whole set

        # An address found after loading shows in the citation, though the evidence row is append-only.
        ev = get_evidence(self.conn, one[0]["evidence_id"])
        self.assertNotIn("file:", ev["citation"])
        self.admin.execute("""UPDATE doc.documents SET canonical_url = 'https://example.vn/03-2019'
                              WHERE canonical_url = 'file:CPTPP_03-2019_TT-BCT.txt'""")
        self.admin.commit()
        ev = get_evidence(self.conn, one[0]["evidence_id"])
        self.assertIn("https://example.vn/03-2019", ev["citation"])

    def test_legal_register(self):
        st = lambda n, d: self.conn.execute("SELECT doc.legal_status(%s, %s)", (n, d)).fetchone()[0]  # noqa: E731
        self.assertEqual(st("11/2020/TT-BCT", "2026-05-09"), "in_force")
        self.assertEqual(st("11/2020/TT-BCT", "2026-05-10"), "expired")
        self.assertEqual(st("14/2026/TT-BCT", "2026-01-01"), "not_yet")
        self.assertEqual(st("14/2026/TT-BCT", "2026-12-22"), "in_force")
        self.assertEqual(st("no/such/TT-BCT", "2026-12-22"), "unknown")
        amended = self.conn.execute("SELECT amended_by FROM doc.v_legal_status WHERE doc_number = '05/2022/TT-BCT'"
                                    ).fetchone()[0]
        self.assertEqual(amended, ["32/2022/TT-BCT (2023-01-01)"])

    @unittest.skipIf(create_connected_server_and_client_session is None, "mcp 1.x not installed")
    def test_mcp_round_trip(self):
        from mi.gateway import server as gw
        gw._state.clear()
        mcp = gw.build_server(conn_factory=lambda: self.conn)

        async def go():
            async with create_connected_server_and_client_session(mcp) as client:
                names = sorted(t.name for t in (await client.list_tools()).tools)
                res = await client.call_tool("query_metric", {"partner": ["USA"], "commodity": ["TOTAL"],
                                                              "frequency": "Y", "period_from": "2025-01-01",
                                                              "dataset": "VN_CUSTOMS_TRADE_MONTHLY"})
                return names, res
        names, res = asyncio.run(go())
        self.assertEqual(names, ["get_evidence", "list_datasets", "query_metric", "search_documents"])
        self.assertFalse(res.isError, res)
        self.assertIn("2000000", res.content[0].text)
        self.assertEqual(gw._state["budget"].used, 1)
        n = self.admin.execute("""SELECT count(*) FROM ops.audit_events WHERE actor = 'agent:gateway'
                                  AND object_type = 'query_metric'""").fetchone()[0]
        self.admin.commit()
        self.assertGreaterEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
