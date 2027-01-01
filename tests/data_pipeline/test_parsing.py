"""Text and documents out of files."""
import hashlib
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

    def test_scanned_page_takes_the_text_a_person_typed_for_this_file(self):
        payload = make_pdf("Dieu 1. Pham vi", "")
        typed = {"sha256": hashlib.sha256(payload).hexdigest(), "text": "Điều 2. Hiệu lực\nTừ ngày 10 tháng 5 năm 2026."}

        def document(*page_texts):
            return build_document(payload, "TT 1.pdf", "", canonical_url="file:x.pdf", title=None, doc_type="legal_text",
                                  publisher=None, sector_codes=[], max_chars=500, overlap=50, page_texts=page_texts)
        doc = document(typed | {"page": 1}, typed | {"page": 2})               # page 1 has its own text
        self.assertEqual([c.page_to for c in doc.chunks if "10 tháng 5" in c.text], [2])
        self.assertIn("Dieu 1. Pham vi", doc.chunks[0].text)
        self.assertIn("+typed:2+chunk", doc.parser)
        self.assertNotIn("typed", document(typed | {"page": 2, "sha256": "of another file"}).parser)


def make_pdf(*pages):
    """One line of text on each page; an empty one stands for a scan."""
    objects = ["<</Type/Catalog/Pages 2 0 R>>",
               f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{4 + 2 * n} 0 R' for n in range(len(pages)))}]>>",
               "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for n, text in enumerate(pages):
        line = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET"
        objects += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents {5 + 2 * n} 0 R>>",
                    f"<</Length {len(line)}>>stream\n{line}\nendstream"]
    body = "".join(f"{n} 0 obj\n{o}\nendobj\n" for n, o in enumerate(objects, 1))
    return f"%PDF-1.4\n{body}trailer\n<</Root 1 0 R/Size {len(objects) + 1}>>\nstartxref\n0\n%%EOF".encode()


if __name__ == "__main__":
    unittest.main()
