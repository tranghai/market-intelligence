"""Text and documents out of files."""
import unittest

from made_up_sources import RULES_TEXT, make_docx
from mi.data_pipeline.infrastructure.parsing.text import extract
from mi.data_pipeline.infrastructure.sources.documents import build_document


class ExtractTest(unittest.TestCase):
    def test_docx(self):
        payload = make_docx(RULES_TEXT.strip().split("\n"), [["Mã HS", "Quy tắc"], ["0901", "Thuần túy"]])
        doc = build_document(payload, "TT_quy_tac_xuat_xu.docx", "", canonical_url="file:x.docx", title=None,
                             doc_type="legal_text", publisher=None, sector_codes=["EXPORT"], max_chars=500, overlap=50)
        self.assertEqual(doc.title, "TT quy tac xuat xu")
        self.assertIsNone(doc.page_count)
        self.assertTrue(any(c.text.startswith("Mã HS | Quy tắc\n0901") for c in doc.chunks))
        self.assertTrue(any(c.section_path[-1:] == ["Điều 4. Cà phê"] for c in doc.chunks))
        self.assertEqual(doc.injection_risk, "none")

    def test_html(self):
        ex = extract(b"<html><head><title>Hi&#7879;p &#273;&#7883;nh</title><script>x()</script></head>"
                     b"<body><p>Dong 1</p><p>Dong 2</p></body></html>", "a.html")
        self.assertEqual((ex.title, ex.pages[0]), ("Hiệp định", "Dong 1\n\nDong 2"))

    def test_unknown_type_is_refused(self):
        with self.assertRaises(ValueError):
            extract(b"\xd0\xcf\x11\xe0 old word file", "a.doc")


if __name__ == "__main__":
    unittest.main()
