"""The models of one role, asked in turn until one answers. A change of model is never silent: the step that is running
notes which model answered, and in place of which."""
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from langchain_openai import ChatOpenAI
from openai import OpenAIError, RateLimitError

from mi.harness.application.ports import ModelUnavailable
from mi.harness.infrastructure.orchestration.step_log import note_model
from mi.harness.infrastructure.time_limit import seconds_left

REST_S = 120                          # for a model that failed, before it is asked first again
WAIT_S = 15                           # when every model failed and one of them only because of too many requests


class WrongForm(ValueError):
    """The model answered, but not in the form asked for."""


class _TooManyRequests(ModelUnavailable):
    """No model answered, and at least one may do so after a wait."""


@dataclass
class RestingModels:
    """Models that failed a moment ago. Shared by all chains, so that one step warns the others."""
    seconds: float = REST_S
    _until: dict[str, float] = field(default_factory=dict)

    def add(self, model: str) -> None:
        self._until[model] = time.monotonic() + self.seconds

    def __contains__(self, model: str) -> bool:
        return self._until.get(model, 0) > time.monotonic()


class ModelChain:
    def __init__(self, chats: Sequence[ChatOpenAI], resting: RestingModels, wait_s: float = WAIT_S):
        """chats: the preferred model first."""
        self._chats, self._resting, self._wait_s = chats, resting, wait_s

    def run[T](self, use: Callable[[ChatOpenAI], T]) -> T:
        """What use makes of the first model that answers; use raises OpenAIError or WrongForm when it does not. Raises
        ModelUnavailable when none does, after one more round if it may help to wait."""
        try:
            return self._one_round(use)
        except _TooManyRequests:
            if seconds_left(self._wait_s) < self._wait_s:
                raise
        time.sleep(self._wait_s)
        return self._one_round(use)

    def _one_round[T](self, use: Callable[[ChatOpenAI], T]) -> T:
        first, failed = self._chats[0].model_name, []
        for chat in sorted(self._chats, key=lambda c: c.model_name in self._resting):       # resting ones last
            seconds_left(1)
            model = chat.model_name
            instead_of = first if model != first else None
            try:
                answer = use(chat)
            except (OpenAIError, WrongForm) as exc:
                if isinstance(exc, OpenAIError):
                    self._resting.add(model)
                note_model(model, instead_of, type(exc).__name__)
                failed.append((model, exc))
            else:
                note_model(model, instead_of)
                return answer
        may_pass = any(isinstance(exc, RateLimitError) for _, exc in failed)
        raise (_TooManyRequests if may_pass else ModelUnavailable)(
            "; ".join(_why(model, exc) for model, exc in failed)) from failed[-1][1]


def _why(model: str, exc: Exception) -> str:
    if isinstance(exc, WrongForm):
        return f"model {model} trả lời sai mẫu hai lần"
    return f"model {model} không trả lời ({type(exc).__name__})"
