"""The time one question may take, known to every step of it."""
from __future__ import annotations

import time
from collections.abc import Callable
from contextvars import ContextVar, copy_context
from queue import Empty, Queue
from threading import Thread

from mi.research.application.ports import OutOfTime

_ends_at: ContextVar[float | None] = ContextVar("ends_at", default=None)


def seconds_left(at_most: float) -> float:
    """For one step or request. Raises OutOfTime when the question has none left."""
    if (end := _ends_at.get()) is None:
        return at_most
    if (left := end - time.monotonic()) <= 0:
        raise OutOfTime("đã hết thời gian cho câu hỏi này")
    return min(at_most, left)


def within(seconds: float, job: Callable[[], None]) -> Exception | None:
    """Run job, and come back when it ends or when the time is over, with what went wrong. A job that is still
    waiting for a model then stops by itself at its next step; its result is not used."""
    ended: Queue[Exception | None] = Queue()

    def run() -> None:
        _ends_at.set(time.monotonic() + seconds)
        try:
            job()
            ended.put(None)
        except Exception as exc:       # noqa: BLE001 - handed to the caller, who is in another thread
            ended.put(exc)

    Thread(target=copy_context().run, args=(run,), daemon=True).start()
    try:
        return ended.get(timeout=seconds)
    except Empty:
        return OutOfTime(f"chưa trả lời xong trong {seconds / 60:g} phút")
