"""Documents on a built database: versions, evidence, index jobs. The index is Qdrant in memory with the hash
embedder (no model download)."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import psycopg

from integration import COLLECTION, DB_READY, approve, gateway_connection, ingest_connection, memory_index, run_dataset
from made_up_sources import RULES_TEXT
from mi.data_pipeline.application.check_documents import check_documents
from mi.data_pipeline.application.index_documents import index_documents
from mi.data_pipeline.infrastructure.postgres.index_queue import PostgresIndexQueue
from mi.data_pipeline.infrastructure.postgres.loaded_texts import PostgresLoadedTexts
from mi.data_pipeline.infrastructure.sources import documents
from mi.data_pipeline.infrastructure.storage.local import LocalStore
from mi.entrypoints import bootstrap
from mi.shared.infrastructure.embedding.hashing import HashEmbedder


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class DocumentRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = LocalStore(cls.tmp.name)
        cls.admin = psycopg.connect()
        cls.conn = ingest_connection()
        approve(cls.admin, "VN_LEGAL_FTA_TEXTS")

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.admin.close()
        cls.tmp.cleanup()

    def q(self, sql, *args):
        row = self.admin.execute(sql, args).fetchone()
        self.admin.commit()
        return row[0]

    def run_files(self, files, urls):
        return run_dataset(self.conn, "VN_LEGAL_FTA_TEXTS", self.store, {"files": files, "source_urls": urls})

    def test_load_version_and_index(self):
        f = Path(self.tmp.name) / "TT_thu_nghiem.txt"
        f.write_text(RULES_TEXT, encoding="utf-8")
        url = "https://vbpl.vn/test/thu-nghiem"
        s = self.run_files([str(f)], [url])
        self.assertEqual((s.state, s.docs_new, s.docs_unchanged), ("SUCCEEDED", 1, 0), s)
        n = s.chunks_new
        self.assertGreater(n, 1)
        self.assertEqual(self.q("""SELECT count(*) FROM evidence.evidence_items e JOIN doc.document_chunks c
                                   ON c.chunk_id = e.target_id WHERE e.kind = 'chunk' AND e.source_url = %s""", url), n)
        self.assertEqual(self.q("""SELECT count(*) FROM ops.index_outbox WHERE op = 'upsert' AND processed_at IS NULL
                                   AND cardinality(chunk_ids) = %s""", n), 1)
        # Same file again: nothing new. Changed text: a second version, and the old chunks queued for deletion.
        s = self.run_files([str(f)], [url])
        self.assertEqual((s.docs_new, s.docs_unchanged, s.chunks_new), (0, 1, 0), s)
        f.write_text(RULES_TEXT.replace("Cà phê nhân", "Cà phê nhân và cà phê rang"), encoding="utf-8")
        s = self.run_files([str(f)], [url])
        self.assertEqual((s.docs_new, s.docs_unchanged), (1, 0), s)
        self.assertEqual(self.q("""SELECT max(v.version_no) FROM doc.document_versions v JOIN doc.documents d
                                   USING (document_id) WHERE d.canonical_url = %s AND v.is_current""", url), 2)
        self.assertEqual(self.q("SELECT count(*) FROM ops.index_outbox WHERE op = 'delete' AND processed_at IS NULL"), 1)

        client, index = memory_index()
        done = index_documents(PostgresIndexQueue(self.conn), index, HashEmbedder())
        self.assertEqual(done.failed, 0, done)
        current = self.q("""SELECT count(*) FROM doc.document_chunks c JOIN doc.document_versions v USING (version_id)
                            JOIN doc.documents d USING (document_id) WHERE d.canonical_url = %s AND v.is_current""", url)
        self.assertEqual(client.count(COLLECTION).count, current)   # the first version's points were deleted
        mine = [t for t in PostgresLoadedTexts(self.conn).current() if t.title == "TT thu nghiem"]
        self.conn.rollback()
        self.assertTrue(check_documents(mine, index, {hashlib.sha256(f.read_bytes()).hexdigest(): f.name}).complete)
        with gateway_connection() as conn:
            tools = bootstrap.retrieval_tools(conn, lambda: (index, HashEmbedder(), None))
            hits = tools.search_documents("quy tắc xuất xứ cà phê rang", 3)
        self.assertIn("Cà phê nhân và cà phê rang", hits[0]["text"])
        self.assertEqual(hits[0]["section"], "Chương II > Điều 4. Cà phê")
        self.assertIsNotNone(hits[0]["evidence_id"])
        self.assertEqual(self.q("SELECT count(*) FROM ops.index_outbox WHERE processed_at IS NULL"), 0)

    def test_z_address_added_later_and_new_chunker(self):
        f = Path(self.tmp.name) / "CPTPP_97-2020_TT-BCT.txt"
        f.write_text(RULES_TEXT.replace("Cà phê", "Ca cao"), encoding="utf-8")
        url = "https://congbao.example.vn/97-2020"
        with mock.patch.object(documents, "CHUNKER", 1):
            self.assertEqual(self.run_files([str(f)], []).docs_new, 1)
        doc = lambda: self.admin.execute("""SELECT count(DISTINCT d.document_id), max(d.canonical_url), max(v.version_no)
                                            FROM doc.documents d JOIN doc.document_versions v USING (document_id)
                                            WHERE d.doc_number = '97/2020/TT-BCT'""").fetchone()  # noqa: E731
        self.assertEqual(doc(), (1, "file:CPTPP_97-2020_TT-BCT.txt", 1))
        s = self.run_files([str(f)], [url])                   # same text, newer chunker, address now known
        self.assertEqual(s.docs_new, 1, s)
        self.assertEqual(doc(), (1, url, 2))
        for urls in ([url], []):                              # again, with and without the address
            s = self.run_files([str(f)], urls)
            self.assertEqual((s.docs_new, s.docs_unchanged), (0, 1), s)
            self.assertEqual(doc(), (1, url, 2))
        self.assertEqual(self.q("SELECT source_url FROM ingest.raw_assets WHERE source_url LIKE '%%97-2020%%'"), url)
        self.assertEqual(self.q("""SELECT count(*) FROM evidence.evidence_items e JOIN doc.document_chunks c
                                   ON c.chunk_id = e.target_id JOIN doc.document_versions v USING (version_id)
                                   JOIN doc.documents d USING (document_id) WHERE d.doc_number = '97/2020/TT-BCT'
                                     AND v.is_current AND e.source_url <> %s""", url), 0)


if __name__ == "__main__":
    unittest.main()
