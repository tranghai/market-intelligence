"""RAGAS: how faithful an answer is to the passages it was written from, and whether they held what was needed."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections import ContextRecall, Faithfulness

from mi.evaluation.application.check_agent import CheckedAnswer
from mi.shared.infrastructure.llm.roles import RoleSettings

TIMEOUT_S = 180


@dataclass(frozen=True)
class RagasScores:
    faithfulness: float               # share of the statements in the answer that the passages support
    context_recall: float             # share of the approved answer that the passages support


class RagasJudge:
    def __init__(self, role: RoleSettings):
        own = {"temperature": 0, "max_tokens": 8192}
        if role.provider == "nim":
            own["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        client = AsyncOpenAI(api_key=role.api_key, base_url=role.base_url, timeout=TIMEOUT_S, max_retries=2)
        self._runner = asyncio.Runner()    # one event loop for all questions: the client keeps connections of it
        self._llm = llm_factory(role.model, client=client, **(own if role.provider != "openai" else {}))

    def score(self, answer: CheckedAnswer) -> RagasScores:
        return self._runner.run(self._score(answer))

    async def _score(self, a: CheckedAnswer) -> RagasScores:
        faithful = await Faithfulness(llm=self._llm).ascore(
            user_input=a.question, response=" ".join(a.lines), retrieved_contexts=a.contexts)
        recall = await ContextRecall(llm=self._llm).ascore(
            user_input=a.question, reference=a.reference, retrieved_contexts=a.contexts)
        return RagasScores(float(faithful.value), float(recall.value))
