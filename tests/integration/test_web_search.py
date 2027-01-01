"""search_web on a built database, as mi_app. The pages are invented; nothing leaves this machine."""
import unittest

import psycopg

from integration import DB_READY, approve, gateway_connection
from mi.entrypoints import bootstrap
from mi.retrieval.application.ports import WebPage
from mi.retrieval.application.web import WebSearchRefused

PAGE = WebPage("https://www.customs.gov.vn/tin-1", "Tin thử nghiệm", "Xuất khẩu tháng 12 ước đạt 1,2 tỷ USD.")


class FakeSearcher:
    def __init__(self, *pages):
        self.pages, self.asked = list(pages), []

    def search(self, query, domains, limit):
        self.asked.append((query, domains))
        return self.pages

    def read(self, url, query):
        self.asked.append((query, url))
        return next((p for p in self.pages if p.url == url), None)


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class WebSearchTest(unittest.TestCase):
    def setUp(self):
        self.admin = psycopg.connect(autocommit=True)
        self.addCleanup(self.admin.close)
        self.conn = gateway_connection()
        self.addCleanup(self.conn.close)
        approve(self.admin, "WEB_SEARCH")
        self.set_quota(40)

    def set_quota(self, quota):
        self.admin.execute("""UPDATE catalog.access_policies SET daily_quota = %s WHERE dataset_id =
                              (SELECT dataset_id FROM catalog.source_datasets WHERE dataset_code = 'WEB_SEARCH')""", (quota,))

    def tools(self, searcher):
        return bootstrap.retrieval_tools(self.conn, None, web=searcher)

    def test_address_and_day_are_kept_as_evidence_but_not_the_text(self):
        tools = self.tools(FakeSearcher(PAGE))
        hit = tools.search_web("xuất khẩu tháng 12")[0]
        self.assertFalse(hit["reviewed"])
        evidence = tools.get_evidence(hit["evidence_id"])
        self.assertEqual((hit["text"], evidence["source_url"]), (PAGE.text, PAGE.url))
        self.assertEqual(self.admin.execute("SELECT quote_excerpt FROM evidence.evidence_items WHERE evidence_id = %s",
                                            (hit["evidence_id"],)).fetchone(), (None,))
        self.assertRegex(evidence["citation"], r"^www\.customs\.gov\.vn, Tin thử nghiệm, https://\S+, xem ngày \d{4}-")
        self.assertEqual(tools.search_web("lần nữa")[0]["evidence_id"], hit["evidence_id"])      # the same excerpt, one row

    def test_pages_of_other_sites_are_dropped_even_when_the_search_engine_sends_them(self):
        others = [WebPage(url, "x", "x") for url in ("https://evilcustoms.gov.vn/a", "https://customs.gov.vn.example.com/a",
                                                     "http://customs.gov.vn/a", "https://example.com/?customs.gov.vn")]
        searcher = FakeSearcher(*others, PAGE)
        self.assertEqual([h["url"] for h in self.tools(searcher).search_web("q")], [PAGE.url])
        self.assertIn("vbpl.vn", searcher.asked[0][1])

    def test_only_pages_of_reviewed_sites_are_read(self):
        searcher = FakeSearcher(PAGE)
        tools = self.tools(searcher)
        self.assertEqual([h["text"] for h in tools.read_web_page(PAGE.url, "tháng 12")], [PAGE.text])
        self.assertEqual(tools.read_web_page("https://www.customs.gov.vn/khong-co", "q"), [])
        for url in ("https://customs.gov.vn.example.com/a", "http://customs.gov.vn/a", "https://localhost/a"):
            with self.assertRaisesRegex(WebSearchRefused, "tên miền"):
                tools.read_web_page(url, "q")
        self.assertEqual(len(searcher.asked), 2)

    def test_long_text_is_cut_to_what_may_be_read(self):
        hit = self.tools(FakeSearcher(WebPage(PAGE.url, "dài", "a" * 5000))).search_web("q")[0]
        self.assertEqual(len(hit["text"]), 1500)

    def test_no_search_past_the_quota_without_a_key_or_without_approval(self):
        searcher = FakeSearcher(PAGE)
        self.set_quota(0)
        with self.assertRaisesRegex(WebSearchRefused, "hết 0 lượt"):
            self.tools(searcher).search_web("q")
        self.set_quota(40)
        with self.assertRaisesRegex(WebSearchRefused, "TAVILY_API_KEY"):
            self.tools(None).search_web("q")
        self.admin.execute("UPDATE catalog.source_datasets SET license_status = 'PENDING_REVIEW' WHERE dataset_code = 'WEB_SEARCH'")
        with self.assertRaisesRegex(WebSearchRefused, "chưa được duyệt"):
            self.tools(searcher).search_web("q")
        self.assertEqual(searcher.asked, [])


if __name__ == "__main__":
    unittest.main()
