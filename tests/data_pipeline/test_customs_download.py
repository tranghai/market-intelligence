"""The download of the Customs tables, with a made-up website."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from mi.data_pipeline.application.ports.sources import FetchFailed, Response
from mi.data_pipeline.application.sync_customs_tables import CustomsDownload
from mi.data_pipeline.domain.access import AccessPolicy
from mi.data_pipeline.domain.customs_tables import Table, TableCatalog, day_of, other_side
from mi.data_pipeline.infrastructure.http.polite_fetcher import PoliteFetcher
from mi.data_pipeline.infrastructure.storage.local import LocalTableFolder

ADDRESSES = Path(__file__).resolve().parents[2] / "registry" / "customs_addresses.tsv"
TODAY = date(2026, 12, 23)


class CustomsDownloadTest(unittest.TestCase):
    def setUp(self):
        self.catalog = TableCatalog()          # no official tables: the search for preliminary ones is tested
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.calls = []

    def fetcher(self, answer, quota=None):
        def transport(url, headers, timeout):
            self.calls.append(url)
            return answer(url)
        policy = AccessPolicy(allow_domains=("files.customs.gov.vn",), respect_robots=False, min_interval_s=0,
                              user_agent="test", daily_quota=quota, max_bytes=10**6)
        return PoliteFetcher(policy, transport=transport, sleep=lambda s: None)

    def download(self, http, tables, today=TODAY):
        self.log = []
        return CustomsDownload(LocalTableFolder(self.folder), self.catalog, http, today, self.log.append).run(tables)

    def run_it(self, http, flows="MX", today=TODAY):
        return self.download(http, self.catalog.wanted(today, flows), today)

    @staticmethod
    def site(url):          # groups online on the 9th, countries on the 13th (or the next working day)
        day = date(*(int(x) for x in url.split("/")[-4:-1]))
        start = 9 if "-2" in url.rsplit("/", 1)[-1][6:] else 13
        while date(day.year, day.month, start).weekday() > 4:
            start += 1
        if "(VN-SB)" in url and day.day == start:
            return Response(url, 200, b"%PDF-1.7", {})
        raise FetchFailed(url, 404, "")

    def test_finds_both_sides_and_resumes(self):
        for _ in range(20):
            before = len(self.calls)
            r = self.run_it(self.fetcher(self.site, quota=100))
            self.assertLessEqual(len(self.calls) - before, 100)
            if r == "done":
                break
            self.assertEqual(r, "limit")
        self.assertEqual((r, len(list(self.folder.glob("*.pdf")))), ("done", 140))     # 2 sides x 35 months x 2
        self.assertEqual(len(self.calls), len(set(self.calls)))                         # nothing asked for twice
        # Once the import table is found, the export table is taken from the same address, in one request.
        self.assertEqual(len([u for u in self.calls if "X(" in u.upper().rsplit("/", 1)[-1]]), 70)
        # ... and at once, before the search for other import tables goes on.
        i = next(i for i, u in enumerate(self.calls) if "X(" in u.upper().rsplit("/", 1)[-1])
        self.assertEqual(other_side(self.calls[i - 1]), self.calls[i])
        n = len(self.calls)
        self.assertEqual((self.run_it(self.fetcher(self.site)), len(self.calls)), ("done", n))

    def test_dead_addresses_are_not_tried_for_the_other_side(self):
        """August 2024: online late, on the 19th. April 2024: the table by country has an odd spelling."""
        late = {"2024/9/19/2024-t8-2", "2024/9/19/2024-t8-5"}

        def site(url):
            name = url.rsplit("/", 1)[-1]
            if any(k in url for k in late) or url.endswith(
                    ("2024/5/10/2024-t4-2n(vn-sb).pdf", "2024/5/10/2024-t4-2x(vn-sb).pdf", "2024/5/10/2024-T4-5X(vn-sb).pdf")):
                return Response(url, 200, b"%PDF-1.7", {})
            raise FetchFailed(url, 404, name)
        tables = [Table(f, ym, False) for f in ("016.T", "021.T", "015.T", "020.T") for ym in ((2024, 8), (2024, 4), (2024, 1))]
        self.assertEqual(self.download(self.fetcher(site), tables), "done")
        got = {p.name for p in self.folder.glob("*.pdf")}
        self.assertEqual({n for n in got if "2024-08" in n}, {f"{f}_2024-08.pdf" for f in ("016T", "021T", "015T", "020T")})
        self.assertEqual({n for n in got if "2024-04" in n}, {"016T_2024-04.pdf", "015T_2024-04.pdf", "020T_2024-04.pdf"})
        january = [u for u in self.calls if "/2024-T1-" in u.upper()]
        self.assertTrue(january and not any("X(" in u.upper() for u in january))      # exports: nothing left to try
        self.assertEqual(len(self.calls), len(set(self.calls)))

    def test_official_and_revised_tables(self):
        """One request each, at the address read on the Customs page. Without it the preliminary table stays."""
        self.catalog = TableCatalog.from_tsv(ADDRESSES.read_text(encoding="utf-8"))

        def site(url):                      # two official tables are not where they should be
            if "2024-T07T-5" in url or ("2024-T07-" in url.upper() or "2024-T7-" in url.upper()) and "/2024/8/9/" not in url:
                raise FetchFailed(url, 404, "")
            return Response(url, 200, b"%PDF-new", {})
        (self.folder / "021T_2024-07.pdf").write_bytes(b"%PDF-old")
        tables = [t for t in self.catalog.wanted(TODAY) if t.month in ((2024, 7), (2025, 1), (2026, 6))]
        self.assertTrue(all(t.final for t in tables) and len(tables) == 12)
        self.assertEqual(self.download(self.fetcher(site), tables), "done")
        got = {p.name for p in self.folder.glob("*.pdf")}
        self.assertEqual({n for n in got if "2024-07" in n}, {"016T_2024-07_chinhthuc.pdf", "015T_2024-07_chinhthuc.pdf",
                                                              "021T_2024-07.pdf", "020T_2024-07.pdf"})
        self.assertEqual((len([n for n in got if "chinhthuc" in n]), len([n for n in got if "dieuchinh" in n])), (6, 4))
        self.assertTrue(any("GIỮ BẢN SƠ BỘ  021T_2024-07.pdf" in x for x in self.log), self.log)

    def test_a_table_not_online_yet_is_asked_for_again(self):
        def nothing(url):
            raise FetchFailed(url, 404, "")
        early = date(2024, 2, 7)                # the only month is January 2024
        self.assertEqual(self.run_it(self.fetcher(nothing), "M", early), "done")
        self.assertTrue(all(day_of(u) <= early for u in self.calls))
        self.assertTrue(any("CHƯA ĐĂNG" in line for line in self.log), self.log)
        self.assertTrue(all(day_of(u) < early for u in LocalTableFolder(self.folder).progress["missing"]))

    def test_a_refusal_or_no_network_stops_and_marks_nothing(self):
        def refuse(url):
            raise FetchFailed(url, 403, "")

        def offline(url):
            raise OSError("getaddrinfo failed")
        for answer in (refuse, offline):
            self.calls.clear()
            self.assertEqual(self.run_it(self.fetcher(answer)), "stopped")
            self.assertEqual(len(self.calls), 3)
            self.assertEqual(LocalTableFolder(self.folder).progress["missing"], [])


if __name__ == "__main__":
    unittest.main()
