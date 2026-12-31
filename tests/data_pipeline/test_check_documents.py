"""Files, database and index compared, with made-up texts."""
import unittest

from mi.data_pipeline.application.check_documents import check_documents
from mi.data_pipeline.application.ports.documents import LoadedText


class FakeIndex:
    def __init__(self, **licences):
        self._licences = licences

    def licences(self):
        return self._licences


def text(*chunks, sha="s1", pages_without_text=0):
    return LoadedText("Thông tư giả", "VN_LEGAL_FTA_TEXTS", "01/2020/TT-BCT", sha, list(chunks), pages_without_text)


class CheckDocumentsTest(unittest.TestCase):
    def test_complete_when_file_database_and_index_agree(self):
        report = check_documents([text("a", "b")], FakeIndex(a="APPROVED", b="APPROVED"), {"s1": "tt.pdf"})
        self.assertTrue(report.complete)
        self.assertEqual((report.checks[0].file, report.checks[0].in_index), ("tt.pdf", 2))

    def test_what_a_search_cannot_find_is_named(self):
        for index in (FakeIndex(a="APPROVED"), FakeIndex(a="APPROVED", b="PENDING_REVIEW")):
            report = check_documents([text("a", "b")], index, {})
            self.assertEqual((report.checks[0].problems, report.complete), (["thiếu 1 đoạn trong Qdrant"], False))

    def test_a_file_that_was_not_loaded_is_named(self):
        report = check_documents([text("a")], FakeIndex(a="APPROVED"), {"s1": "tt.pdf", "s2": "quên.pdf"})
        self.assertEqual((report.files_not_loaded, report.complete), (["quên.pdf"], False))

    def test_points_of_an_old_version_are_counted(self):
        report = check_documents([text("a")], FakeIndex(a="APPROVED", old="APPROVED"), {})
        self.assertEqual((report.unknown_points, report.complete), (1, False))

    def test_a_scan_shows_as_pages_without_text(self):
        report = check_documents([text(pages_without_text=3)], FakeIndex(), {})
        self.assertEqual(report.checks[0].problems, ["không có đoạn chữ nào", "3 trang không có chữ"])


if __name__ == "__main__":
    unittest.main()
