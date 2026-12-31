"""Which model is asked, and when, with models made up here."""
import unittest
from types import SimpleNamespace

import httpx
from openai import APITimeoutError, NotFoundError, RateLimitError

from mi.harness.application.ports import ModelUnavailable, OutOfTime
from mi.harness.infrastructure.llm.model_chain import ModelChain, RestingModels, WrongForm
from mi.harness.infrastructure.time_limit import within

REQUEST = httpx.Request("POST", "http://127.0.0.1/v1")
BUSY = RateLimitError("429", response=httpx.Response(429, request=REQUEST), body=None)
GONE = NotFoundError("404", response=httpx.Response(404, request=REQUEST), body=None)
HANGS = APITimeoutError(REQUEST)


class ModelChainTest(unittest.TestCase):
    def setUp(self):
        self.asked, self.resting = [], RestingModels()

    def run_chain(self, wait_s=0, **replies):
        """replies: for each model what it gives in turn; the last one again and again."""
        def use(chat):
            self.asked.append(chat.model_name)
            given = replies[chat.model_name]
            reply = given.pop(0) if len(given) > 1 else given[0]
            if isinstance(reply, Exception):
                raise reply
            return reply
        return ModelChain([SimpleNamespace(model_name=m) for m in replies], self.resting, wait_s).run(use)

    def test_the_preferred_model_is_enough_when_it_answers(self):
        self.assertEqual((self.run_chain(a=["A"], b=["B"]), self.asked), ("A", ["a"]))

    def test_the_next_model_answers_whatever_went_wrong(self):
        for failure in (BUSY, GONE, HANGS, WrongForm("x")):
            self.setUp()
            self.assertEqual((self.run_chain(a=[failure], b=["B"]), self.asked), ("B", ["a", "b"]), failure)

    def test_a_model_that_failed_is_not_asked_first_again(self):
        self.run_chain(a=[HANGS], b=["B"])
        self.run_chain(a=["A"], b=["B"])
        self.assertEqual(self.asked, ["a", "b", "b"])

    def test_after_its_rest_it_is_first_again(self):
        self.resting = RestingModels(seconds=0)
        self.run_chain(a=[HANGS], b=["B"])
        self.assertEqual(self.run_chain(a=["A"], b=["B"]), "A")

    def test_a_reply_in_a_wrong_form_is_no_reason_to_rest(self):
        self.run_chain(a=[WrongForm("x")], b=["B"])
        self.assertEqual(self.run_chain(a=["A"], b=["B"]), "A")

    def test_when_all_are_busy_they_are_asked_once_more(self):
        self.assertEqual((self.run_chain(a=[BUSY, "A"], b=[BUSY]), self.asked), ("A", ["a", "b", "a"]))

    def test_it_does_not_ask_for_ever(self):
        with self.assertRaisesRegex(ModelUnavailable, "model a không trả lời .RateLimitError.; model b không trả lời"):
            self.run_chain(a=[BUSY], b=[HANGS])
        self.assertEqual(self.asked, ["a", "b", "a", "b"])

    def test_waiting_is_for_too_many_requests_only(self):
        with self.assertRaisesRegex(ModelUnavailable, "model b trả lời sai mẫu"):
            self.run_chain(a=[GONE], b=[WrongForm("x")])
        self.assertEqual(self.asked, ["a", "b"])

    def test_it_does_not_wait_longer_than_the_question_has(self):
        failure = within(1, lambda: self.run_chain(wait_s=5, a=[BUSY]))
        self.assertIn("RateLimitError", str(failure))
        self.assertNotIsInstance(failure, OutOfTime)
        self.assertEqual(self.asked, ["a"])

    def test_the_end_of_the_time_is_not_the_fault_of_a_model(self):
        with self.assertRaises(OutOfTime):
            self.run_chain(a=[OutOfTime("hết giờ")], b=["B"])
        self.assertEqual(self.asked, ["a"])


if __name__ == "__main__":
    unittest.main()
