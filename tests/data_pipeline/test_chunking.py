"""Splitting legal texts and tables into chunks."""
import unittest

from made_up_sources import RULES_TEXT
from mi.data_pipeline.domain.chunking import chunk_document, chunk_table, chunk_text, heading_level


class ChunkTest(unittest.TestCase):
    def test_articles_and_sections(self):
        chunks = chunk_text([RULES_TEXT], max_chars=400, min_chars=80)
        sections = [c.section_path for c in chunks]
        self.assertIn(["Chương II", "Điều 3. Hàng dệt may"], sections)
        coffee = [c for c in chunks if "Cà phê nhân" in c.text][0]
        self.assertEqual(coffee.section_path, ["Chương II", "Điều 4. Cà phê"])
        self.assertTrue(coffee.text.startswith("Điều 4"))
        for c in chunks:                      # the span points at the text in the page-joined document
            self.assertEqual(RULES_TEXT[c.char_end - 8:c.char_end], c.text[-8:])

    def test_mentions_are_not_headings(self):
        for line in ("Phụ lục II ban hành kèm theo Thông tư này, những nguyên liệu đó phải có xuất xứ",
                     "Điều 5 Thông tư này và được sử dụng làm nguyên liệu", "Chương II Thông tư này",
                     "Điều 7 và Điều 8 Thông tư này", "Phụ lục I hoặc Phụ lục II"):
            self.assertIsNone(heading_level(line), line)
        for line, level in (("Phụ lục II", 0), ("PHỤ LỤC II: QUY TẮC CỤ THỂ", 0), ("Chương 61 Quần áo và hàng may mặc", 1),
                            ("CHƯƠNG II", 1), ("Mục 1. Quy định chung", 2), ("Điều 7. Cộng gộp", 3), ("Article 5", 3)):
            self.assertEqual(heading_level(line), level, line)

    def test_one_article_per_label(self):
        """RCEP 05/2022: Điều 7 is short, and used to be stored under the label of Điều 8."""
        text = ("CHƯƠNG II\nCÁCH XÁC ĐỊNH XUẤT XỨ\nĐiều 7. Cộng gộp\nHàng hóa theo quy định tại\n"
                "Điều 5 Thông tư này được coi là có xuất xứ.\nĐiều 8. Hàm lượng giá trị khu vực\n1. Công thức trực tiếp.\n"
                "Nguyên liệu nêu tại\nPhụ lục II ban hành kèm theo Thông tư này phải có xuất xứ thuần túy.\n"
                "Điều 9. Vận chuyển\nHàng hóa giữ nguyên xuất xứ khi vận chuyển trực tiếp.\n")
        chunks = chunk_text([text])
        self.assertEqual([c.section_path for c in chunks],
                         [["CHƯƠNG II", "Điều 7. Cộng gộp"], ["CHƯƠNG II", "Điều 8. Hàm lượng giá trị khu vực"],
                          ["CHƯƠNG II", "Điều 9. Vận chuyển"]])
        self.assertIn("Phụ lục II ban hành", chunks[1].text)
        toc = chunk_text(["Mục lục\n" + "\n".join(f"Điều {i}. Tên điều {i}" for i in range(1, 6))])
        self.assertEqual([c.section_path for c in toc], [[]])       # a contents list belongs to no article

    def test_table_chunks_repeat_header(self):
        rows = [["Mã HS", "Mô tả", "Quy tắc"]] + [[f"61{i:02d}", f"Áo loại {i}", "Cắt may"] for i in range(30)]
        chunks = chunk_table(rows, 4, max_chars=200)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(c.text.startswith("Mã HS | Mô tả | Quy tắc\n") and c.page_from == 4 for c in chunks))
        self.assertEqual(sum(c.text.count("\n") for c in chunks), 30)

    def test_excerpt_limit(self):
        chunks = chunk_document([RULES_TEXT * 3], [], max_chars=300, overlap=0)
        self.assertTrue(all(len(c.text) <= 300 for c in chunks))


if __name__ == "__main__":
    unittest.main()
