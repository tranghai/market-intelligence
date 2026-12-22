"""Checks of scripts/fetch_fta_texts.py without the network. Draft by Claude, 2026-12-22."""
import importlib.util
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fetch_fta_texts", ROOT / "scripts" / "fetch_fta_texts.py")
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

BODY = "\n".join(f"Điều {i}. Quy định {'x' * 60}" for i in range(1, 6))
PAGE = f"<html><body><nav>Menu</nav><p>Quảng cáo</p><p>Số: 98/2026/TT-BCT</p><p>{BODY.replace(chr(10), '</p><p>')}</p></body></html>"


def docx(text):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paras = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in text.splitlines())
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body>{paras}</w:body></w:document>')
    return b.getvalue()


class FetchTest(unittest.TestCase):
    def run_main(self, bodies, folder, urls, **extra):
        lst = folder.parent / "list.yaml"
        import yaml
        lst.write_text(yaml.safe_dump({"texts": [{"name": "A_98-2026_TT-BCT", "doc_number": "98/2026/TT-BCT",
                                                  "min_chars": 300, "min_articles": 5, "urls": urls, **extra}]}))

        def fake(url):
            if url not in bodies:
                raise RuntimeError("HTTP 404")
            return bodies[url]
        with mock.patch.object(fetch, "download", fake):
            return fetch.main(["--dir", str(folder), "--list", str(lst)])

    def test_falls_back_and_cuts_menus(self):
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / "fta"
            folder.mkdir()
            (folder / "sources.txt").write_text("gone.pdf|https://x/gone\nkeep.txt|https://x/keep\n", encoding="utf-8")
            (folder / "keep.txt").write_text("của người dùng", encoding="utf-8")
            wrong = docx("Số: 97/2026/TT-BCT\n" + BODY)       # another circular: refused
            short = docx("Số: 98/2026/TT-BCT\n" + BODY.replace("Điều 3.", "Khoản 3."))
            code = self.run_main({"u1": wrong, "u2": short, "u3": PAGE.encode()}, folder, ["u0", "u1", "u2", "u3"])
            self.assertEqual(code, 0)
            text = (folder / "A_98-2026_TT-BCT.txt").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("Số: 98/2026/TT-BCT"), text[:60])
            src = (folder / "sources.txt").read_text(encoding="utf-8")
            self.assertEqual(src, "keep.txt|https://x/keep\nA_98-2026_TT-BCT.txt|u3\n")
            self.assertIn("gone.pdf", (folder / "sources.bak").read_text(encoding="utf-8"))
            self.assertEqual(self.run_main({}, folder, ["u3"]), 0)    # there already: no download

    def test_missing_is_reported(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(self.run_main({"u1": b"\xd0\xcf\x11\xe0 old word"}, Path(t) / "fta", ["u1"]), 2)

    def test_real_list_names_match_numbers(self):
        import yaml
        from mi.connectors.documents import doc_number_of
        texts = yaml.safe_load((ROOT / "registry" / "fta_sources.yaml").read_text(encoding="utf-8"))["texts"]
        for w in texts:
            self.assertEqual(doc_number_of("", w["name"] + ".pdf"), w["doc_number"], w["name"])
            self.assertTrue(w["urls"])


if __name__ == "__main__":
    unittest.main()
