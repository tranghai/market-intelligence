"""Timing a brief both ways, with runs made up here."""
import unittest
from datetime import UTC, datetime, timedelta

from mi.evaluation.application.compare_research import compare, verdicts
from mi.harness.application.brief import Brief, Outline, Section, SubQuestion
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun, ModelUse, Step

START = datetime(2027, 1, 1, tzinfo=UTC)
TOPICS = {"cà phê": Outline("cà phê", (SubQuestion("a", "a"), SubQuestion("b", "b")))}


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.ways, self.seconds = [], {1: 20, 3: 12}

    def write(self, topic, outline, at_once):
        """Two questions of 10 seconds; side by side the second begins 2 seconds after the first."""
        self.ways.append(at_once)
        begins = [0, self.seconds[at_once] - 10]
        uses = [ModelUse("a", None, "OpenAIRateLimitError"), ModelUse("b", "a")]
        sections = tuple(Section(p.heading, FinishedRun("b", p.question, Reply(["đáp"], [], []), None, [Step("write", START, models=uses)],
                                                        {"m": (10, 5)}, START + timedelta(seconds=s), START + timedelta(seconds=s + 10)))
                         for p, s in zip(outline.parts, begins))
        return Brief("1", topic, outline, sections, (), {}, START, START)

    def test_the_time_is_from_the_first_question_to_the_last_answer(self):
        one, other = compare(TOPICS, 1, 3, self.write)
        self.assertEqual((one.seconds, other.seconds), (20, 12))
        self.assertEqual((one.answered, one.tokens, one.refused, one.stood_in), (2, 30, 2, 2))

    def test_the_two_ways_take_turns_to_begin(self):
        list(compare(TOPICS, 2, 3, self.write))
        self.assertEqual(self.ways, [1, 3, 3, 1])

    def test_verdict(self):
        verdict = verdicts(list(compare(TOPICS, 3, 3, self.write)))[0]
        self.assertTrue(verdict.is_faster and verdict.same_answers)
        self.seconds = {1: 20, 3: 25}
        self.assertFalse(verdicts(list(compare(TOPICS, 1, 3, self.write)))[0].is_faster)


if __name__ == "__main__":
    unittest.main()
