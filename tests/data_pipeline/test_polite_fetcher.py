"""The HTTP client follows the dataset's access policy."""
import unittest
import urllib.error

from made_up_sources import FakeApis
from mi.data_pipeline.application.ports.sources import FetchFailed, PolicyBlocked, Response
from mi.data_pipeline.domain.access import AccessPolicy
from mi.data_pipeline.infrastructure.http.polite_fetcher import PoliteFetcher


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


class RobotsNetworkErrorTest(unittest.TestCase):
    def fetcher(self, failures):
        calls = []

        def transport(url, headers, timeout):
            calls.append(url)
            if len(calls) <= failures:
                raise urllib.error.URLError("getaddrinfo failed")
            return Response(url, 200, b"User-agent: *\nAllow: /", {})

        f = PoliteFetcher(AccessPolicy(allow_domains=("www.nso.gov.vn",), respect_robots=True, min_interval_s=0),
                          transport=transport)
        f.sleep = lambda s: None
        return f, calls

    def test_retries_then_goes_on(self):
        f, calls = self.fetcher(2)
        self.assertEqual(f.get("https://www.nso.gov.vn/a").status, 200)
        self.assertEqual(len(calls), 4)

    def test_no_network_is_a_fetch_failure(self):
        f, calls = self.fetcher(99)
        with self.assertRaises(FetchFailed):
            f.get("https://www.nso.gov.vn/a")
        self.assertTrue(all(c.endswith("/robots.txt") for c in calls))


if __name__ == "__main__":
    unittest.main()
