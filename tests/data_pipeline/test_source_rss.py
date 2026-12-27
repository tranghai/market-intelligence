"""News feeds."""
import unittest

from mi.data_pipeline.infrastructure.sources.rss import item_document, parse_feed

RSS = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Tin</title>
<item><title>Xuat khau ca phe tang manh</title><link>https://news.example.vn/a1</link>
<pubDate>Mon, 21 Dec 2026 08:00:00 +0700</pubDate><description>&lt;p&gt;Kim ngach ca phe 11 thang dat muc cao.&lt;/p&gt;</description></item>
<item><title>Tin cu</title><link>https://news.example.vn/a0</link><pubDate>Mon, 01 Jan 2024 08:00:00 +0700</pubDate>
<description>Cu.</description></item>
<item><title>Khong co link</title><description>x</description></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Thuy san sang EU</title><link href="https://news.example.vn/b1"/><updated>2026-12-20T10:00:00Z</updated>
<summary>""" + ("Rat dai. " * 80).encode() + b"""</summary></entry></feed>"""


class FeedTest(unittest.TestCase):
    def test_rss_and_atom(self):
        items = parse_feed(RSS)
        self.assertEqual([i["link"] for i in items], ["https://news.example.vn/a1", "https://news.example.vn/a0"])
        self.assertEqual(items[0]["summary"], "Kim ngach ca phe 11 thang dat muc cao.")
        atom = parse_feed(ATOM)
        doc = item_document(atom[0], 300, "news.example.vn")
        self.assertEqual((doc.doc_type, doc.canonical_url, len(doc.chunks)), ("news", "https://news.example.vn/b1", 1))
        self.assertLessEqual(len(doc.chunks[0].text), 300)

    def test_entities_refused(self):
        with self.assertRaises(ValueError):
            parse_feed(b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "b">]><rss></rss>')


if __name__ == "__main__":
    unittest.main()
