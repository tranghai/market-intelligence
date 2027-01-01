"""The history of the chat, written and read as mi_app. The run is invented."""
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg

from integration import DB_READY, gateway_connection
from mi.harness.application.brief import Brief, Outline, Section, SubQuestion, SummaryPoint
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun, ModelUse, Step, ToolUse
from mi.harness.infrastructure.postgres.memory import PostgresMemory
from mi.harness.infrastructure.postgres.runs import PostgresRuns

NOW = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class RunsTest(unittest.TestCase):
    def setUp(self):
        self.admin = psycopg.connect(autocommit=True)
        self.addCleanup(self.admin.close)
        self.evidence = str(self.admin.execute("SELECT evidence_id FROM evidence.evidence_items LIMIT 1").fetchone()[0])

    def runs(self, name):
        conn, user = self.person(name)
        return PostgresRuns(conn, user, provider="nim", code_version="abc", traced=False)

    def memory(self, name):
        return PostgresMemory(*self.person(name))

    def person(self, name):
        """Someone in a tenant of their own, connected."""
        tenant = self.admin.execute("INSERT INTO core.tenants (code, name) VALUES (%s, %s) ON CONFLICT (code) DO UPDATE "
                                    "SET name = EXCLUDED.name RETURNING tenant_id", (name, name)).fetchone()[0]
        user = self.admin.execute("INSERT INTO core.app_users (email) VALUES (%s) ON CONFLICT (email) DO UPDATE "
                                  "SET email = EXCLUDED.email RETURNING user_id", (f"{name}@example.invalid",)).fetchone()[0]
        conn = gateway_connection()
        self.addCleanup(conn.close)
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(tenant),))
        return conn, str(user)

    def finished(self, question, **changes):
        steps = [Step("read", NOW, 20, [ToolUse("get_evidence", {"evidence_id": self.evidence}, 5, (self.evidence,))],
                      [ModelUse("a", None, "RateLimitError"), ModelUse("b", "a")])]
        reply = Reply(["Cà phê giảm 5,3%."], ["Số sơ bộ."], ["Hải quan"], evidence={"Cà phê giảm 5,3%.": (self.evidence,)})
        return FinishedRun(**{"conversation": "c1", "question": question, "reply": reply, "stopped": None, "steps": steps,
                              "tokens": {"m": (10, 5)}, "started_at": NOW, "finished_at": NOW + timedelta(seconds=42)} | changes)

    def test_answer_is_kept_with_its_evidence_and_read_again(self):
        store = self.runs("history-a")
        store.save(self.finished("Cà phê tăng hay giảm?"))
        latest = store.latest(5)[0]
        self.assertEqual((latest.question, latest.seconds), ("Cà phê tăng hay giảm?", 42))
        self.assertIn("Lưu ý:\n- Số sơ bộ.", latest.answer)
        kept = self.admin.execute("""
            SELECT c.text, c.final_support::text, s.node_name, s.summary, t.tool_name, u.input_tokens
            FROM research.research_runs r JOIN research.claims c USING (run_id)
            JOIN research.claim_evidence e USING (claim_id) JOIN research.research_tasks k ON k.run_id = r.run_id
            JOIN research.agent_steps s ON s.task_id = k.task_id JOIN research.tool_calls t USING (step_id)
            JOIN ops.llm_usage u ON u.run_id = r.run_id
            WHERE r.question = 'Cà phê tăng hay giảm?' ORDER BY r.created_at DESC LIMIT 1""").fetchone()
        self.assertEqual(kept, ("Cà phê giảm 5,3%.", "supported", "read", "a: RateLimitError; b instead of a", "get_evidence", 10))

    def test_question_without_an_answer_is_kept_with_the_reason(self):
        store = self.runs("history-b")
        store.save(self.finished("?", reply=None, stopped="chưa trả lời xong trong 3 phút"))
        self.assertIn("3 phút", store.latest(1)[0].answer)

    def test_brief_is_kept_with_its_outline_and_sections(self):
        outline = Outline("Cà phê", (SubQuestion("Tổng quan", "Cà phê?"), SubQuestion("Gạo", "Gạo?")))
        sections = (Section("Tổng quan", self.finished("Cà phê?")),
                    Section("Gạo", self.finished("Gạo?", reply=None, stopped="hết lượt")))
        summary = (SummaryPoint("Cà phê giảm 5,3%.", (1,)),)
        store = self.runs("history-e")
        store.save_brief(Brief("b1", "Nông sản", outline, sections, summary, {"m": (7, 3)}, NOW, NOW + timedelta(seconds=9)))
        kept = self.admin.execute("""
            SELECT r.scope->>'brief', p.plan->>'title', array_agg(t.status ORDER BY t.objective),
                   (SELECT array_agg(c.section_key) FROM research.claims c WHERE c.run_id = r.run_id),
                   (SELECT sum(u.input_tokens) FROM ops.llm_usage u WHERE u.run_id = r.run_id)
            FROM research.research_runs r JOIN research.research_plans p USING (run_id)
            JOIN research.research_tasks t USING (run_id) WHERE r.question = 'Nông sản'
            GROUP BY r.run_id, p.plan ORDER BY r.created_at DESC LIMIT 1""").fetchone()
        self.assertEqual(kept, ("b1", "Cà phê", ["done", "failed"], ["1.answer"], 27))
        self.assertEqual(store.latest(5), [])

    def test_a_conversation_is_read_again_in_order(self):
        store = self.runs("history-f")
        conversation = str(uuid4())
        for question in ("Cà phê?", "còn gạo?"):
            store.save(self.finished(question, conversation=conversation))
        store.save(self.finished("lỗi", conversation=conversation, reply=None, stopped="hết lượt"))
        store.save(self.finished("chuyện khác", conversation=str(uuid4())))
        self.assertEqual([(t.question, t.answer) for t in store.turns(conversation)],
                         [("Cà phê?", "Cà phê giảm 5,3%."), ("còn gạo?", "Cà phê giảm 5,3%.")])
        self.assertEqual(store.latest(4)[-1].conversation, conversation)

    def test_notes_belong_to_one_person(self):
        mine, other = self.memory("memory-a"), self.memory("memory-b")
        for note in mine.notes():
            mine.forget(note)
        mine.add("tôi làm xuất khẩu cà phê")
        kept = mine.notes()
        self.assertEqual([n.text for n in kept], ["tôi làm xuất khẩu cà phê"])
        self.assertEqual(other.notes(), [])
        other.forget(kept[0])
        self.assertEqual(mine.notes(), kept)
        mine.forget(kept[0])
        self.assertEqual(mine.notes(), [])

    def test_another_tenant_sees_nothing(self):
        self.runs("history-c").save(self.finished("Câu của người khác"))
        self.assertNotIn("Câu của người khác", [r.question for r in self.runs("history-d").latest(50)])


if __name__ == "__main__":
    unittest.main()
