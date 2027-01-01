"""A brief from topic to report, with an editor and answers made up here."""
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

from mi.harness.application.agent import Agent, Handover
from mi.harness.application.brief import Outline, SubQuestion, SummaryPoint, as_markdown
from mi.harness.application.ports import ModelUnavailable
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun
from mi.harness.infrastructure.orchestration.brief_graph import BriefGraph, UnknownBrief
from mi.harness.infrastructure.orchestration.checkpoints import kept_steps
from mi.harness.infrastructure.orchestration.question_graph import QuestionGraph

TODAY = date(2027, 1, 1)


class FakeEditor:
    def __init__(self, *questions, fails=False):
        self.questions, self.fails, self.outlines = questions, fails, 0

    def outline(self, topic, today):
        self.outlines += 1
        return Outline("Cà phê", tuple(SubQuestion(f"Phần {q}", q) for q in self.questions))

    def summary(self, topic, sections):
        if self.fails:
            raise ModelUnavailable("quá tải")
        return (SummaryPoint(" ".join(s.text for s in sections), tuple(range(1, len(sections) + 1))),)


class Answers:
    """Answers each question after a while; those in broken fail as long as they are there. stop_at: the program
    is stopped at the question asked in this place."""

    def __init__(self, seconds=0.0, broken=(), stop_at=None):
        self.seconds, self.broken, self.stop_at = seconds, set(broken), stop_at
        self.asked, self.now, self.most, self._lock = [], 0, 0, threading.Lock()

    def __call__(self, question, today):
        began = datetime.now(UTC)
        with self._lock:
            self.asked.append(question)
            self.now += 1
            self.most = max(self.most, self.now)
        time.sleep(self.seconds)
        with self._lock:
            self.now -= 1
        if len(self.asked) == self.stop_at:
            raise KeyboardInterrupt
        reply = None if question in self.broken else Reply([f"Đáp {question}."], ["số sơ bộ"], ["Hải quan", f"nguồn {question}"])
        return FinishedRun("b", question, reply, None if reply else "hết lượt", [], {}, began, datetime.now(UTC))


class BriefGraphTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "steps.sqlite"

    def brief(self, editor, answers, *, at_once=3, resume=False, brief_id="b"):
        with kept_steps(self.path) as steps:
            graph = BriefGraph(brief_id, editor, answers, [], lambda said: None, at_once, steps)
            return graph.resume() if resume else graph.write("cà phê", TODAY)

    def test_sections_keep_the_order_of_the_outline(self):
        brief = self.brief(FakeEditor("a", "b", "c", "d"), Answers())
        self.assertEqual([s.run.question for s in brief.sections], ["a", "b", "c", "d"])
        self.assertEqual(brief.summary[0].text, "Đáp a. Đáp b. Đáp c. Đáp d.")

    def test_no_more_questions_run_together_than_allowed(self):
        for at_once in (1, 2):
            answers = Answers(seconds=0.05)
            self.brief(FakeEditor("a", "b", "c", "d"), answers, at_once=at_once, brief_id=str(at_once))
            self.assertEqual(answers.most, at_once)

    def test_side_by_side_takes_less_time(self):
        side_by_side, one_by_one = (self.brief(FakeEditor("a", "b", "c"), Answers(seconds=0.2), at_once=n, brief_id=str(n))
                                    for n in (3, 1))
        took = [(b.finished_at - b.started_at).total_seconds() for b in (side_by_side, one_by_one)]
        self.assertLess(took[0], 0.45)
        self.assertGreater(took[1], 0.6)

    def test_a_brief_that_stopped_goes_on_without_asking_again(self):
        answers = Answers(stop_at=3)
        with self.assertRaises(KeyboardInterrupt):
            self.brief(FakeEditor("a", "b", "c"), answers, at_once=1)
        editor = FakeEditor()
        brief = self.brief(editor, answers, resume=True)
        self.assertEqual((sorted(answers.asked[:3]), editor.outlines), (["a", "b", "c"], 0))
        self.assertEqual(answers.asked[2:], [answers.asked[2]] * 2)                 # only the one it stopped at
        self.assertEqual([s.text for s in brief.sections], ["Đáp a.", "Đáp b.", "Đáp c."])

    def test_an_answer_is_kept_as_soon_as_it_is_there(self):
        """Read from the file while the next question still runs, as a program that was killed would leave it."""
        kept, path = [], self.path

        class Killed(Answers):
            def __call__(self, question, today):
                if len(self.asked) == 2:
                    time.sleep(0.3)
                    with closing(sqlite3.connect(path)) as file:
                        kept.extend(file.execute("SELECT task_id FROM writes WHERE channel = 'sections'"))
                return super().__call__(question, today)
        self.brief(FakeEditor("a", "b", "c"), Killed(), at_once=1)
        self.assertEqual(len(kept), 2)

    def test_resuming_a_complete_brief_asks_only_what_has_no_answer(self):
        answers = Answers(broken={"b"})
        self.assertIn("**Chưa trả lời được:** hết lượt.", as_markdown(self.brief(FakeEditor("a", "b"), answers)))
        answers.broken.clear()
        brief = self.brief(FakeEditor(), answers, resume=True)
        self.assertEqual(sorted(answers.asked), ["a", "b", "b"])
        self.assertEqual(brief.summary[0].text, "Đáp a. Đáp b.")

    def test_unknown_brief(self):
        with self.assertRaises(UnknownBrief):
            self.brief(FakeEditor("a"), Answers(), resume=True)

    def test_a_brief_without_a_summary_is_still_a_brief(self):
        brief = self.brief(FakeEditor("a", fails=True), Answers())
        self.assertEqual((brief.summary, len(brief.sections)), ((), 1))

    def test_sources_are_numbered_once(self):
        text = as_markdown(self.brief(FakeEditor("a", "b"), Answers()))
        self.assertIn("1. Hải quan\n2. nguồn a\n3. nguồn b\n", text)
        self.assertIn("Nguồn: [1], [3]", text)

    def test_the_reader_is_told_which_questions_have_an_answer(self):
        """The coffee brief of 1 January 2027 said 3 of 5 where 2 were answered."""
        replies = {"đủ": Reply(["Có số."], [], []), "một phần": Reply(["Có ý."], ["Chưa trả lời được: tiêu chí."], [], partial=True),
                   "web": Reply([], ["Chưa có số."], [], from_web=["Theo trang web."]), "không": Reply([], ["Chưa có số."], [])}

        def research(question, today):
            now = datetime.now(UTC)
            return FinishedRun("b", question, replies[question], None, [], {}, now, now)
        brief = self.brief(FakeEditor(*replies), research)
        said = ("1/4 câu hỏi được trả lời đủ từ dữ liệu đã nạp; 1 câu mới trả lời được một phần (mục 2); "
                "1 câu chỉ có thông tin từ web (mục 3); 1 câu chưa trả lời được (mục 4).")
        self.assertEqual((brief.answered, brief.coverage), (1, said))
        self.assertIn(said, as_markdown(brief))

    def test_the_caveat_of_a_figure_follows_the_sentence_of_the_summary(self):
        class Editor(FakeEditor):
            def summary(self, topic, sections):
                return (SummaryPoint("Cảng biển đạt 1,248 tỷ tấn.", (1,), "Không so với năm 2025."),)
        self.assertIn("- Cảng biển đạt 1,248 tỷ tấn. (mục 1) Lưu ý: Không so với năm 2025.\n",
                      as_markdown(self.brief(Editor("a"), Answers())))

    def test_a_question_graph_runs_inside_a_brief(self):
        """Its steps hold things that cannot be kept, such as a lock, so only the brief is."""
        class Reader:
            out_of_scope = ""

            def route(self, question, today):
                return {"one": Handover()}

        def look_up(task, _):
            return threading.Lock()

        def answer(task, _):
            return Reply([task.part], [], [])
        agents = {"one": Agent((look_up, answer), lambda question, part: question)}

        def research(question, today):
            return QuestionGraph(Reader(), agents, None, []).run("b", question, today)
        self.assertEqual([s.text for s in self.brief(FakeEditor("a", "b"), research).sections], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
