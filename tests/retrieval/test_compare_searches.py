"""Three ways of searching: what the index asks, and how the hits are judged."""
import unittest
from datetime import date

from qdrant_client import QdrantClient, models

from mi.retrieval.application.compare_searches import Found, expected_articles, search_all
from mi.retrieval.application.golden_check import RetrievalCheck
from mi.shared.application.ports.embedding import Vectors
from mi.shared.application.ports.vector_index import IndexPoint
from mi.shared.infrastructure.qdrant.vector_index import QdrantIndex

BY_MEANING, BY_WORDS = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"


class SearchByTest(unittest.TestCase):
    def test_each_way_uses_its_own_vectors(self):
        client = QdrantClient(":memory:")
        client.create_collection("c", vectors_config={"dense": models.VectorParams(size=2, distance="Cosine")},
                                 sparse_vectors_config={"sparse": models.SparseVectorParams()})
        payload = {"license_status": "APPROVED", "tenant_scope": "shared"}
        QdrantIndex(client, "c").upsert([IndexPoint(BY_MEANING, Vectors([1.0, 0.0], [7], [1.0]), payload),
                                         IndexPoint(BY_WORDS, Vectors([0.0, 1.0], [5], [1.0]), payload)])
        question = Vectors([1.0, 0.1], [5], [1.0])
        first = {way: QdrantIndex(client, "c", way).search(question, 2)[0].chunk_id
                 for way in (("dense",), ("sparse",))}
        self.assertEqual(first, {("dense",): BY_MEANING, ("sparse",): BY_WORDS})
        self.assertEqual(len(QdrantIndex(client, "c").search(question, 2)), 2)


class JudgeSearchTest(unittest.TestCase):
    def test_articles_named_in_the_golden_set(self):
        self.assertEqual(expected_articles("Điều 5, Điều 7; Phụ lục I, II"), {5, 7})
        self.assertEqual(expected_articles("Điều 19–21; Phụ lục VI"), {19, 20, 21})
        self.assertEqual(expected_articles("Danh mục văn bản"), set())

    def test_place_of_the_article(self):
        def hit(number, section):
            return {"doc_number": number, "section": section, "legal_status": "in_force"}
        hits = [hit("05/2022/TT-BCT", "Điều 26. Khác"), hit("02/2021/TT-BCT", "Phụ lục I > Điều 26. Mẫu"),
                hit("02/2021/TT-BCT", "Chương IV > Điều 26. Thời hạn")]
        question = {"id": "F", "question": "?", "as_of": date(2026, 12, 22), "expected_location": "Điều 26",
                    "expected_doc_numbers": ["02/2021/TT-BCT"]}
        check = RetrievalCheck(search=lambda q, day: hits, status=lambda n, day: "in_force", loaded=lambda n: True)
        found = search_all([question], check)
        self.assertEqual(found, [Found("F", True, {26}, 3, found[0].seconds)])
        check.loaded = lambda n: False
        self.assertEqual(search_all([question], check), [])


if __name__ == "__main__":
    unittest.main()
