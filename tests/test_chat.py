"""The commands of the chat, with an invented agent."""
import io
import unittest
from contextlib import contextmanager, redirect_stdout
from datetime import UTC, datetime
from unittest import mock

from mi.entrypoints.cli.chat import Chat, _read
from mi.entrypoints.settings import Settings
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun, PastRun
from mi.harness.domain.follow_up import Note, Turn


class FakeStore:
    def __init__(self):
        self.runs = []

    def save(self, run):
        self.runs.append(run)

    def latest(self, limit):
        return [PastRun(r.question, datetime.now(UTC), 1, "đáp", r.conversation) for r in reversed(self.runs)][:limit]

    def turns(self, conversation):
        return [Turn(r.question, "đáp") for r in self.runs if r.conversation == conversation]


class FakeMemory:
    def __init__(self):
        self.kept = []

    def notes(self):
        return list(self.kept)

    def add(self, text):
        self.kept.append(Note(text, text))

    def forget(self, note):
        self.kept.remove(note)


class FakeGraph:
    def __init__(self):
        self.earlier, self.notes = [], []

    def run(self, conversation, question, today, earlier, notes):
        self.notes.append([n.text for n in notes])
        self.earlier.append([t.question for t in earlier])
        reply, stopped = self.reply(question, earlier), None
        if question == "lâu":
            reply, stopped = None, "chưa trả lời xong trong 3 phút"
        return FinishedRun(conversation, question, reply, stopped, [], {}, datetime.now(UTC), datetime.now(UTC))

    def reply(self, question, earlier):
        return Reply([f"đáp {question}"], [], [], understood="câu đủ ý" if earlier else None,
                     labels=("MARITIME", "FNB"))


class ChatTest(unittest.TestCase):
    def setUp(self):
        self.store, self.graph = FakeStore(), FakeGraph()

        @contextmanager
        def question_graph(*args):
            yield self.graph
        patch = mock.patch("mi.entrypoints.bootstrap.question_graph", question_graph)
        patch.start()
        self.addCleanup(patch.stop)
        self.chat = Chat(Settings.from_env({}), self.store, FakeMemory(), web=False)

    def said(self, action, *args):
        with redirect_stdout(io.StringIO()) as out:
            action(*args)
        return out.getvalue()

    def test_the_industries_of_a_question_are_shown_by_name(self):
        self.assertIn("Ngành: Hàng hải, Dịch vụ ăn uống", self.said(self.chat.ask, "một"))

    def test_follow_up_sees_the_turns_before_it_until_a_new_conversation(self):
        self.said(self.chat.ask, "một")
        self.assertIn("Hiểu là: câu đủ ý", self.said(self.chat.ask, "hai"))
        self.said(self.chat.command, "/moi")
        self.said(self.chat.ask, "ba")
        self.assertEqual(self.graph.earlier, [[], ["một"], []])
        self.assertNotEqual(self.store.runs[0].conversation, self.store.runs[2].conversation)

    def test_question_that_runs_out_of_time_is_said_and_kept(self):
        self.assertIn("3 phút", self.said(self.chat.ask, "lâu"))
        self.assertEqual(self.store.runs[0].stopped, "chưa trả lời xong trong 3 phút")

    def test_mark_that_powershell_adds_is_not_part_of_the_question(self):
        with mock.patch("builtins.input", return_value="\ufeffcà phê? "):
            self.assertEqual(_read(), "cà phê?")

    def test_history(self):
        self.said(self.chat.ask, "một")
        self.said(self.chat.ask, "hai")
        self.assertIn("2.", self.said(self.chat.command, "/lichsu"))
        self.assertIn("một\n\nđáp", self.said(self.chat.command, "/xem 2"))
        self.assertIn("Không có", self.said(self.chat.command, "/xem 3"))

    def test_an_old_conversation_is_taken_up_again(self):
        for typed in ("một", "hai"):
            self.said(self.chat.ask, typed)
        self.said(self.chat.command, "/moi")
        self.said(self.chat.ask, "ba")
        self.assertIn("- một\n  - hai", self.said(self.chat.command, "/mo 2"))
        self.said(self.chat.ask, "bốn")
        self.assertEqual(self.graph.earlier[-1], ["một", "hai"])
        self.assertEqual(self.store.runs[0].conversation, self.store.runs[3].conversation)

    def test_what_should_be_remembered_goes_with_every_question_until_forgotten(self):
        self.said(self.chat.command, "/nho tôi làm xuất khẩu cà phê")
        self.said(self.chat.command, "/moi")
        self.said(self.chat.ask, "một")
        self.assertIn("1. tôi làm xuất khẩu cà phê", self.said(self.chat.command, "/nho"))
        self.assertIn("Không có", self.said(self.chat.command, "/quen 2"))
        self.said(self.chat.command, "/quen 1")
        self.said(self.chat.ask, "hai")
        self.assertEqual(self.graph.notes, [["tôi làm xuất khẩu cà phê"], []])

    def test_notes_have_a_limit(self):
        self.assertIn("tối đa", self.said(self.chat.command, "/nho " + "a" * 301))

    def test_without_a_user_nothing_is_kept(self):
        chat = Chat(Settings.from_env({}), None, None, web=False)
        for command in ("/nho x", "/lichsu", "/mo 1"):
            self.assertIn("MI_USER_ID", self.said(chat.command, command))


if __name__ == "__main__":
    unittest.main()
