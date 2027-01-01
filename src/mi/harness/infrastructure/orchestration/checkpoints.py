"""Where a brief stood, in one SQLite file on this machine: every finished step, so that a later command can go on."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from mi.harness.application.brief import Outline, Section, SubQuestion, SummaryPoint
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun, ModelUse, Step, ToolUse

# The only classes a file may bring back to life: whoever can write the file cannot make it run anything else.
_KEPT = (Outline, SubQuestion, Section, SummaryPoint, FinishedRun, Reply, Step, ToolUse, ModelUse)


@contextmanager
def kept_steps(path: Path) -> Iterator[SqliteSaver]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, check_same_thread=False)) as conn:       # the saver has a lock of its own
        yield SqliteSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=_KEPT))
