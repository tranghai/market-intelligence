"""The harness with agents made up here. That they run at all shows that a new agent needs no change in mi.harness."""
import time
import unittest
from datetime import date

from mi.harness.application.agent import Agent, Handover
from mi.harness.application.ports import ModelUnavailable, OutOfTime
from mi.harness.application.reply import Reply
from mi.harness.domain.follow_up import Note
from mi.harness.infrastructure.orchestration.question_graph import QuestionGraph
from mi.harness.infrastructure.orchestration.step_log import LoggedTools, note_model

TODAY = date(2026, 12, 31)


class FakeReader:
    out_of_scope = "ngoài phạm vi"

    def __init__(self, **parts):
        self.parts, self.labels = parts, {}

    def restate(self, question, earlier, notes):
        return " ".join([question, *(n.text for n in notes)])

    def route(self, question, today):
        return {agent: Handover(part, self.labels.get(agent, {})) for agent, part in self.parts.items()}


class FakeGateway:
    def call(self, tool, **args):
        return [{"evidence_id": "e1", "text": "Cảng Cát Lái"}]


def part_of(question, proposed):
    return proposed or question


def answering(line, **changes):
    """An agent of one step."""
    def look_up(task, _):
        return Reply([f"{line}: {task.part}"], [], [], **changes)
    return Agent((look_up,), part_of)


def ports_agent(tools):
    """An agent of three steps that writes again until its second draft."""
    def read(task, _):
        return tools.call("query_metric", port=task.part)[0]["text"], 0

    def write(_, so_far):
        name, drafts = so_far
        return name, drafts + 1

    def check(_, so_far):
        name, drafts = so_far
        return Reply([f"{name} sau {drafts} bản viết"], [], []) if drafts == 2 else so_far
    return Agent((read, write, check), part_of, again="write")


class QuestionGraphTest(unittest.TestCase):
    def graph(self, reader, fallback=None, on_step=None, **agents):
        return QuestionGraph(reader, agents, fallback, [], on_step)

    def test_a_new_agent_goes_through_its_own_steps(self):
        told = []
        graph = self.graph(FakeReader(maritime=""), on_step=told.append, maritime=ports_agent(LoggedTools(FakeGateway())))
        self.assertEqual(graph.answer("cảng nào?", TODAY).lines, ["Cảng Cát Lái sau 2 bản viết"])
        self.assertEqual(told, ["route", "read", "write", "check", "write", "check"])
        self.assertEqual([(t.tool, t.arguments, t.evidence_ids) for t in graph.steps[1].tools],
                         [("query_metric", {"port": "cảng nào?"}, ("e1",))])

    def test_replies_keep_the_order_of_the_agents_whichever_ends_first(self):
        def slow(task, _):
            time.sleep(0.2)
            return Reply([f"một: {task.part}"], [], [])
        graph = self.graph(FakeReader(third="c", first="a"), first=Agent((slow,), part_of), second=answering("hai"),
                           third=answering("ba"))
        self.assertEqual(graph.answer("?", TODAY).lines, ["một: a", "ba: c"])

    def test_what_the_question_is_about_reaches_the_agent_and_the_reply(self):
        def labelled(task, _):
            return Reply([", ".join(task.labels)], [], [])
        reader = FakeReader(first="", second="")
        reader.labels = {"first": {"cảng": "", "sàn": ""}}
        reply = self.graph(reader, first=Agent((labelled,), part_of), second=answering("hai")).answer("?", TODAY)
        self.assertEqual((reply.lines, reply.labels), (["cảng, sàn", "hai: ?"], ("cảng", "sàn")))

    def test_no_agent_for_the_question_is_said(self):
        self.assertEqual(self.graph(FakeReader(), first=answering("một")).answer("?", TODAY).notes, ["ngoài phạm vi"])

    def test_the_fallback_gets_only_the_parts_without_loaded_data(self):
        def web(part):
            return Reply([], [], [], from_web=[f"web: {part}"])
        graph = self.graph(FakeReader(first="a", second="b"), web, first=answering("một"),
                           second=answering("hai", not_loaded=True))
        self.assertEqual(graph.answer("?", TODAY).from_web, ["web: b"])
        self.assertEqual(sorted(s.name for s in graph.steps), ["look_up", "look_up", "route", "web"])

    def test_an_answer_is_partial_when_one_of_the_agents_has_none(self):
        def nothing(task, _):
            return Reply([], ["chưa có số"], [])
        empty = Agent((nothing,), part_of)
        for other, partial in ((answering("hai"), False), (answering("hai", partial=True), True), (empty, True)):
            graph = self.graph(FakeReader(first="a", second="b"), first=answering("một"), second=other)
            self.assertEqual(graph.answer("?", TODAY).partial, partial)

    def test_one_agent_that_fails_at_once_does_not_stop_the_others(self):
        def broken(task, _):
            raise ModelUnavailable("model x không trả lời")

        def slow(task, _):
            time.sleep(0.2)
            return Reply(["một"], ["sơ bộ"], [])
        graph = self.graph(FakeReader(first="", second=""), lambda part: self.fail("nothing to look for"), first=Agent((slow,), part_of),
                           second=Agent((broken,), part_of))
        reply = graph.answer("?", TODAY)
        self.assertEqual(reply.lines, ["một"])
        self.assertEqual(reply.notes, ["Câu trả lời chưa đủ các phần: model x không trả lời.", "sơ bộ"])

    def test_no_answer_from_any_agent_is_an_error(self):
        def broken(task, _):
            raise ModelUnavailable("model x không trả lời")
        agent = Agent((broken,), part_of)
        with self.assertRaisesRegex(ModelUnavailable, "^model x không trả lời$"):
            self.graph(FakeReader(first="", second=""), first=agent, second=agent).answer("?", TODAY)

    def test_a_model_that_stood_in_is_named_under_the_answer(self):
        def look_up(task, _):
            note_model("a", None, "RateLimitError")
            note_model("b", "a")
            note_model("b", "a")
            note_model("b", "c")
            return Reply(["một"], ["sơ bộ"], [])
        graph = self.graph(FakeReader(first=""), first=Agent((look_up,), part_of))
        self.assertEqual(graph.answer("?", TODAY).notes, ["sơ bộ", "Model a không trả lời được; b làm thay.",
                                                              "Model c không trả lời được; b làm thay."])
        self.assertEqual([(u.model, u.error) for u in graph.steps[1].models][:2], [("a", "RateLimitError"), ("b", None)])

    def test_a_preferred_model_that_answers_later_is_no_stand_in(self):
        def look_up(task, _):
            note_model("a", None, "RateLimitError")
            note_model("a", None)
            return Reply(["một"], [], [])
        self.assertEqual(self.graph(FakeReader(first=""), first=Agent((look_up,), part_of)).answer("?", TODAY).notes, [])

    def test_nothing_ready_in_time_is_an_error(self):
        def slow(task, _):
            time.sleep(0.5)
        with self.assertRaises(OutOfTime):
            self.graph(FakeReader(first=""), first=Agent((slow,), part_of)).answer("?", TODAY, limit_s=0.1)

    def test_an_agent_that_ends_without_a_reply_is_an_error(self):
        def forgets(task, _):
            return "chưa xong"
        with self.assertRaisesRegex(KeyError, "first"):
            self.graph(FakeReader(first=""), first=Agent((forgets,), part_of)).answer("?", TODAY)

    def test_a_note_helps_to_read_a_question_but_brings_no_new_number(self):
        graph = self.graph(FakeReader(first=""), first=answering("một"))
        reply = graph.answer("xuất khẩu bao nhiêu?", TODAY, notes=[Note("1", "cà phê")])
        self.assertEqual((reply.understood, reply.lines), ("xuất khẩu bao nhiêu? cà phê", ["một: xuất khẩu bao nhiêu? cà phê"]))
        self.assertIsNone(self.graph(FakeReader(first=""), first=answering("một")).answer("?", TODAY).understood)


if __name__ == "__main__":
    unittest.main()
