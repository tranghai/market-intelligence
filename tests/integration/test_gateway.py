"""The gateway's tools on a built database, run as mi_app, and once over MCP."""
import asyncio
import tempfile
import unittest
from datetime import date
from pathlib import Path

import psycopg
from mcp.shared.memory import create_connected_server_and_client_session

from integration import DB_READY, approve, gateway_connection, ingest_connection, memory_index, run_dataset
from mi.agents.evidence.domain.claims import Draft, Sentence
from mi.agents.figures.application.compare_trade import compare_trade
from mi.agents.figures.domain.trade_question import TradeQuestion
from mi.agents.origin_rules.application.answer_from_documents import answer_from_documents
from mi.data_pipeline.application.index_documents import index_documents
from mi.data_pipeline.application.legal_register import load_register
from mi.data_pipeline.infrastructure.postgres.index_queue import PostgresIndexQueue
from mi.data_pipeline.infrastructure.postgres.legal_register import PostgresLegalRegister
from mi.data_pipeline.infrastructure.storage.local import LocalStore
from mi.entrypoints import bootstrap
from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.mcp_server.server import build_server
from mi.entrypoints.settings import REGISTRY_DIR, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.harness.application.agent import Task
from mi.shared.infrastructure.embedding.hashing import HashEmbedder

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
     "effective_from": date(2020, 8, 1)},
    {"doc_number": "98/2026/TT-BCT", "title": "Văn bản mới thử nghiệm", "agreement": "TEST",
     "effective_from": date(2026, 5, 10),
     "relations": [{"relation": "repeals", "to_doc": "99/2020/TT-BCT"}]},
]


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class GatewayToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = LocalStore(cls.tmp.name)
        cls.admin = psycopg.connect()
        approve(cls.admin, "VN_CUSTOMS_TRADE_MONTHLY", "VN_LEGAL_FTA_TEXTS")
        # A document of our own, loaded as the ingest role does.
        cls.ingest = ingest_connection()
        f = Path(cls.tmp.name) / "Van ban cong truy xuat.txt"
        f.write_text(LAW, encoding="utf-8")
        old = Path(cls.tmp.name) / "Van ban cu.txt"
        old.write_text(OLD_LAW, encoding="utf-8")
        s = run_dataset(cls.ingest, "VN_LEGAL_FTA_TEXTS", cls.store,
                        {"files": [str(f), str(old)],
                         "source_urls": ["https://vbpl.vn/test/gateway", "https://vbpl.vn/test/old"]})
        assert s.state == "SUCCEEDED", s
        register = read_yaml(REGISTRY_DIR / "legal_register.yaml")["texts"]
        load_register(PostgresLegalRegister(cls.ingest), REGISTER + register)
        cls.client, cls.index = memory_index()
        cls.conn = gateway_connection()
        cls.tools = bootstrap.retrieval_tools(cls.conn, lambda: (cls.index, HashEmbedder(), None))

    def index_new_chunks(self):
        self.assertEqual(index_documents(PostgresIndexQueue(self.ingest), self.index, HashEmbedder()).failed, 0)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.ingest.close()
        cls.admin.close()
        cls.tmp.cleanup()

    def test_list_datasets_only_usable(self):
        codes = {d["dataset_code"]: d for d in self.tools.list_datasets()}
        self.assertIn("VN_CUSTOMS_TRADE_MONTHLY", codes)
        self.assertNotIn("VN_NSO_TRADE_ANNUAL", codes)          # still pending review
        self.assertEqual(codes["VN_LEGAL_FTA_TEXTS"]["excerpt_max_chars"], 1000)
        self.assertGreaterEqual(codes["VN_LEGAL_FTA_TEXTS"]["documents"], 1)
        self.assertEqual(self.tools.list_datasets("no such topic"), [])
        self.assertIn("VN_LEGAL_FTA_TEXTS", [d["dataset_code"] for d in self.tools.list_datasets("FTA")])

    def test_query_trade(self):
        res = self.tools.query_metric("trade", partner="usa", commodity="TOTAL", frequency="Y",
                           period_from="2025-01-01", dataset="VN_CUSTOMS_TRADE_MONTHLY")
        self.assertEqual(res["row_count"], 1, res)
        row = res["rows"][0]
        self.assertEqual((row["partner"], row["value_usd"], row["period_start"], row["is_preliminary"]),
                         ("USA", 2000000, "2025-01-01", False))
        self.assertIn("FOB", res["note"])
        self.assertEqual((row["reporter"], row["partner_name"]), ("VNM", "Hoa Kỳ"))
        ev = self.tools.get_evidence(row["evidence_id"])         # a baseline figure can be cited
        self.assertEqual((ev["kind"], ev["target"]["value_usd"], ev["quote_excerpt"], ev["citation_hop"]),
                         ("trade_flow", 2000000, None, 1))
        self.assertIn("020.T", ev["citation"])
        self.assertTrue(ev["citation"].startswith("Cục Hải quan, "), ev["citation"])
        self.assertEqual(ev["origin_publisher"], "Cục Hải quan")
        mirror = self.tools.query_metric("trade", reporter="usa", partner="VNM", flow="M")
        self.assertTrue(all(r["reporter"] == "USA" for r in mirror["rows"]), mirror)
        none = self.tools.query_metric("trade", partner="USA", commodity="TOTAL", dimensions={"ytd_months": 4})
        self.assertEqual(none["rows"], [])
        cut = self.tools.query_metric("trade", dimensions="any", limit=1)
        self.assertEqual(cut["row_count"], 1)

    def test_search_and_evidence(self):
        self.index_new_chunks()
        hits = self.tools.search_documents("hạt tiêu xuất xứ thuần túy", k=3,
                                dataset="VN_LEGAL_FTA_TEXTS")
        top = [h for h in hits if h["url"] == "https://vbpl.vn/test/gateway"][0]
        self.assertIn("Hạt tiêu", top["text"])
        self.assertTrue(top["may_quote"])
        ev = self.tools.get_evidence(top["evidence_id"])
        self.assertEqual((ev["kind"], ev["source_url"], ev["target"]["title"]),
                         ("chunk", "https://vbpl.vn/test/gateway", "Van ban cong truy xuat"))
        self.assertIn("https://vbpl.vn/test/gateway", ev["citation"])
        self.assertIsNone(self.tools.get_evidence("not-an-id"))

        # Legal validity: the old text is repealed from 2026-05-10.
        q = "quế xuất xứ thuần túy"
        urls = lambda hits: {h["url"]: h for h in hits}  # noqa: E731
        now = urls(self.tools.search_documents(q, k=5,
                                    dataset="VN_LEGAL_FTA_TEXTS", as_of="2026-12-22"))
        self.assertNotIn("https://vbpl.vn/test/old", now)
        self.assertEqual(now["https://vbpl.vn/test/gateway"]["legal_status"], None)   # no number: not a register text
        kept = urls(self.tools.search_documents(q, k=5,
                                     dataset="VN_LEGAL_FTA_TEXTS", as_of="2026-12-22", include_expired=True))
        old = kept["https://vbpl.vn/test/old"]
        self.assertEqual((old["doc_number"], old["legal_status"], old["in_force_until"], old["repealed_by"]),
                         ("99/2020/TT-BCT", "expired", "2026-05-10", ["98/2026/TT-BCT"]))
        then = urls(self.tools.search_documents(q, k=5,
                                     dataset="VN_LEGAL_FTA_TEXTS", as_of="2025-01-01"))
        self.assertEqual(then["https://vbpl.vn/test/old"]["legal_status"], "in_force")
        ev = self.tools.get_evidence(old["evidence_id"])
        self.assertEqual((ev["target"]["doc_number"], ev["target"]["legal_status_today"]), ("99/2020/TT-BCT", "expired"))
        self.assertIn("số 99/2020/TT-BCT", ev["citation"])
        self.assertTrue(ev["citation"].startswith("Bộ Công Thương, "), ev["citation"])

    def test_z_agreements_and_related(self):
        """After test_search_and_evidence, whose index it adds to."""
        rule = "Điều 9. Cộng gộp\nCộng gộp xuất xứ: nguyên liệu của Bên này dùng tại Bên kia được coi là có xuất xứ. "
        files = []
        for name, num, extra in (("EVFTA_14-2026_TT-BCT", "14/2026", "cộng gộp xuất xứ " * 6), ("RCEP_05-2022_TT-BCT", "05/2022", ""),
                                 ("CPTPP_03-2019_TT-BCT", "03/2019", ""), ("CPTPP_06-2020_TT-BCT", "06/2020", None)):
            f = Path(self.tmp.name) / f"{name}.txt"
            body = "Điều 1. Sửa đổi\nThay thế mẫu chứng nhận." if extra is None else rule + extra
            f.write_text(f"Số: {num}/TT-BCT\n{body}\n", encoding="utf-8")
            files.append(str(f))
        s = run_dataset(self.ingest, "VN_LEGAL_FTA_TEXTS", self.store, {"files": files})
        self.assertEqual(s.state, "SUCCEEDED", s)
        self.index_new_chunks()

        def ask(q, **kw):
            return self.tools.search_documents(q, as_of="2026-12-22", **kw)
        nums = lambda hits: [h["doc_number"] for h in hits]  # noqa: E731
        self.assertEqual(set(nums(ask("cộng gộp xuất xứ trong RCEP", k=5))), {"05/2022/TT-BCT"})
        self.assertEqual(set(nums(ask("cộng gộp xuất xứ", k=5, agreement="evfta"))), {"14/2026/TT-BCT"})
        self.assertEqual(set(nums(ask("cộng gộp xuất xứ trong RCEP", k=5, document="03/2019/TT-BCT"))), {"03/2019/TT-BCT"})
        self.assertEqual(ask("cộng gộp", document="99/2019/TT-BCT"), [])
        four = ask("So sánh cộng gộp trong EVFTA, CPTPP và RCEP", k=3)
        self.assertEqual(set(nums(four[:3])), {"14/2026/TT-BCT", "03/2019/TT-BCT", "05/2022/TT-BCT"})
        one = ask("cộng gộp xuất xứ theo CPTPP", k=1)
        self.assertEqual([(h["doc_number"], h["related"]) for h in one],
                         [("03/2019/TT-BCT", None), ("06/2020/TT-BCT", "amends 03/2019/TT-BCT")])
        back = ask("Thay thế mẫu chứng nhận sửa đổi", k=1, agreement="CPTPP")
        self.assertEqual([(h["doc_number"], h["related"]) for h in back],
                         [("06/2020/TT-BCT", None), ("03/2019/TT-BCT", "amended by 06/2020/TT-BCT")])
        before = self.tools.search_documents("cộng gộp xuất xứ theo CPTPP", k=1,
                                  as_of="2019-06-01")             # 06/2020 not in force yet
        self.assertEqual(nums(before), ["03/2019/TT-BCT"])
        self.assertEqual(ask("cộng gộp theo UKVFTA", k=2), [])    # nothing loaded for it: no text of another agreement

        # An address found after loading shows in the citation, though the evidence row is append-only.
        ev = self.tools.get_evidence(one[0]["evidence_id"])
        self.assertNotIn("file:", ev["citation"])
        self.admin.execute("""UPDATE doc.documents SET canonical_url = 'https://example.vn/03-2019'
                              WHERE canonical_url = 'file:CPTPP_03-2019_TT-BCT.txt'""")
        self.admin.commit()
        ev = self.tools.get_evidence(one[0]["evidence_id"])
        self.assertIn("https://example.vn/03-2019", ev["citation"])

    def test_the_rule_of_a_chapter_is_found_for_an_hs_code(self):
        """Annex II of 14/2026 has one row for Chapter 9, in the words of the text; no search for "HS 0901" led there."""
        f = Path(self.tmp.name) / "AKFTA_49-2025_TT-BCT.txt"
        f.write_text("Số: 49/2025/TT-BCT\nPhụ lục II\nQUY TẮC CỤ THỂ MẶT HÀNG\n"
                     "Chương 8 Quả và quả hạch ăn được.\nNguyên liệu thuộc Chương 8 có xuất xứ thuần túy.\n"
                     "Chương 9 Cà phê, chè, chè Paragoay và các loại gia vị.\nSử dụng nguyên liệu từ bất kỳ Nhóm nào để sản xuất.\n"
                     "Chương 90 Dụng cụ quang học.\nNguyên liệu thuộc Nhóm khác.\n"
                     "ex Chương 3 Cá.\nNguyên liệu thuộc Chương 3 có xuất xứ thuần túy.\n"
                     "ex 0306 Động vật giáp xác đã hun khói.\nNguyên liệu thuộc Nhóm 0306 có xuất xứ thuần túy.\n", encoding="utf-8")
        self.assertEqual(run_dataset(self.ingest, "VN_LEGAL_FTA_TEXTS", self.store, {"files": [str(f)]}).state, "SUCCEEDED")
        self.index_new_chunks()

        def hits(question):
            return self.tools.search_documents(question, k=1, as_of="2026-12-22")

        def rules(question):
            return [h["text"] for h in hits(question) if (h["related"] or "").startswith("rule")]
        for question in ("Quy tắc xuất xứ AKFTA cho cà phê (mã HS 0901)?", "Tiêu chí AKFTA cho HS 0901.11?"):
            self.assertTrue(any("bất kỳ Nhóm nào" in h["text"] for h in hits(question)), question)
            self.assertFalse(any("quang học" in text for text in rules(question)), question)
        self.assertTrue(any("giáp xác" in h["text"] for h in hits("Quy tắc AKFTA cho tôm hun khói, mã HS 0306?")))
        self.assertEqual(rules("Quy tắc xuất xứ AKFTA cho cà phê?"), [])

    def test_reranker_puts_the_best_passages_first(self):
        self.index_new_chunks()
        query = "hàng hóa có xuất xứ"
        in_order = [h["chunk_id"] for h in self.tools.search_documents(query, k=3, include_expired=True)]

        class Reversed:
            """Prefers what the index puts last."""
            def scores(self, question, passages):
                self.seen = question, passages
                return list(range(len(passages)))
        reranker = Reversed()
        tools = bootstrap.retrieval_tools(self.conn, lambda: (self.index, HashEmbedder(), reranker))
        hits = tools.search_documents(query, k=3, include_expired=True)
        self.assertNotEqual([h["chunk_id"] for h in hits], in_order)
        self.assertEqual(hits[0]["score"], len(reranker.seen[1]) - 1)
        self.assertEqual(reranker.seen[0], query)
        self.assertIn(hits[0]["text"], reranker.seen[1][-1])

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

    def test_words_become_codes_and_codes_become_an_answer(self):
        gateway = Gateway(Settings.from_env({}), connect=lambda: self.conn)
        codes = gateway.call("find_codes", text="Xuất khẩu dệt may và cà phê sang Mỹ, Nhật Bản")
        self.assertEqual([c["code"] for c in codes["commodities"]], ["TEXTILES", "COFFEE"])
        self.assertEqual([c["code"] for c in codes["partners"]], ["USA", "JPN"])
        question = TradeQuestion("TOTAL", "Tất cả hàng hóa", "USA", "Hoa Kỳ", "X", 2025, 2024)
        answer = compare_trade(gateway, question)
        self.assertEqual(answer.claims[0].text, "Trị giá xuất khẩu tất cả hàng hóa sang Hoa Kỳ năm 2025: 2,0 triệu USD.")
        self.assertEqual(len(answer.sources), 1)

    def test_text_about_another_country_is_left_out(self):
        self.index_new_chunks()
        mexico = [REGISTER[0] | {"title": "Quy định về xuất khẩu hàng dệt may sang Mê-hi-cô"}, *REGISTER[1:]]
        load_register(PostgresLegalRegister(self.ingest), mexico)
        self.addCleanup(load_register, PostgresLegalRegister(self.ingest), REGISTER)

        def numbers(markets):
            hits = self.tools.search_documents("quế xuất xứ thuần túy", as_of="2025-12-22", markets=markets)
            return [h["doc_number"] for h in hits]
        self.assertNotIn("99/2020/TT-BCT", numbers(["JPN"]))
        self.assertIn("99/2020/TT-BCT", numbers(["JPN", "MEX"]))
        self.assertIn("99/2020/TT-BCT", numbers(None))

    def test_question_about_a_repealed_text_is_answered_with_its_status(self):
        self.index_new_chunks()
        gateway = Gateway(Settings.from_env({}), connect=lambda: self.conn, search=lambda: (self.index, HashEmbedder(), None))

        class Specialist:
            def search_more(self, question, today, found, search, *, not_enough=False):
                search("quế xuất xứ thuần túy")

            def write(self, question, passages, problems):
                number = next(n for n in range(1, 20) if "Quế" in passages.split(f"[{n}] ")[1].split("\n\n")[0])
                return Draft((Sentence("Không, Thông tư 99/2020/TT-BCT hết hiệu lực từ 10/05/2026.", (number,)),))
        question = "Quế: dùng Thông tư 99/2020/TT-BCT được không?"
        reply = answer_from_documents(gateway, Specialist(), Task(question, question, date(2026, 12, 28)))
        self.assertEqual(len(reply.lines), 1, reply.rejected)
        self.assertEqual(reply.notes, ["99/2020/TT-BCT đã hết hiệu lực từ 10/05/2026; thay bằng 98/2026/TT-BCT"])
        self.assertIn("https://vbpl.vn/test/old", reply.sources[0])

    def test_mcp_round_trip(self):
        gateway = Gateway(Settings.from_env({"MI_GATEWAY_MAX_CALLS": "2"}), connect=lambda: self.conn)
        mcp = build_server(gateway)

        async def go():
            async with create_connected_server_and_client_session(mcp) as client:
                names = sorted(t.name for t in (await client.list_tools()).tools)
                res = await client.call_tool("query_metric", {"partner": ["USA"], "commodity": ["TOTAL"],
                                                              "frequency": "Y", "period_from": "2025-01-01",
                                                              "dataset": "VN_CUSTOMS_TRADE_MONTHLY"})
                return names, res, await client.read_resource("mi://datasets")
        names, res, datasets = asyncio.run(go())
        self.assertIn("VN_CUSTOMS_TRADE_MONTHLY", datasets.contents[0].text)
        self.assertEqual(names, ["find_codes", "find_indicators", "get_evidence", "list_datasets", "query_metric",
                                 "read_web_page", "search_documents", "search_web"])
        self.assertFalse(res.isError, res)
        self.assertIn("2000000", res.content[0].text)
        self.assertEqual(gateway.budget.used, 2)
        with self.assertRaisesRegex(RuntimeError, "budget used up"):
            gateway.call("list_datasets")
        n = self.admin.execute("""SELECT count(*) FROM ops.audit_events WHERE actor = 'agent:gateway'
                                  AND object_type = 'query_metric'""").fetchone()[0]
        self.admin.commit()
        self.assertGreaterEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
