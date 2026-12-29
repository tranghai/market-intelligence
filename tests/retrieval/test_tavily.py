import io
import json
import unittest
import urllib.error
from unittest import mock

from mi.retrieval.application.web import WebSearchRefused
from mi.retrieval.infrastructure.web_search.tavily import TavilySearcher


class TavilyTest(unittest.TestCase):
    def search(self, **answer):
        with mock.patch("urllib.request.urlopen", **answer) as urlopen:
            return TavilySearcher("made-up-key").search("cà phê", ["moit.gov.vn"], 5), urlopen

    def test_domains_go_with_the_request_and_passages_come_back(self):
        found = {"results": [{"url": "https://moit.gov.vn/a", "title": None, "content": "đoạn"}]}
        pages, urlopen = self.search(return_value=io.BytesIO(json.dumps(found).encode()))
        sent = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual((sent["include_domains"], sent["search_depth"]), (["moit.gov.vn"], "advanced"))
        self.assertEqual((pages[0].title, pages[0].text), ("https://moit.gov.vn/a", "đoạn"))

    def test_failure_is_refused_without_the_key_in_the_message(self):
        for error in (urllib.error.HTTPError("u", 432, "limit", None, None), TimeoutError()):
            with self.assertRaises(WebSearchRefused) as caught:
                self.search(side_effect=error)
            self.assertNotIn("made-up-key", str(caught.exception))
        with self.assertRaises(WebSearchRefused):
            self.search(return_value=io.BytesIO(b"<html>"))


if __name__ == "__main__":
    unittest.main()
