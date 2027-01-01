"""A brief on a topic: an outline of questions, the answer to each, and a summary of the answers."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from mi.harness.application.reply import FROM_WEB, as_text
from mi.harness.application.run_record import FinishedRun


@dataclass(frozen=True)
class SubQuestion:
    heading: str
    question: str                     # can be read and answered alone


@dataclass(frozen=True)
class Outline:
    title: str
    parts: tuple[SubQuestion, ...]


@dataclass(frozen=True)
class Section:
    heading: str
    run: FinishedRun

    @property
    def text(self) -> str:
        """The checked statements; what comes from the web is not among them."""
        return as_text(self.run.reply.lines) if self.run.reply else ""

    @property
    def caveats(self) -> Mapping[str, str]:
        """As in Reply."""
        return self.run.reply.caveats if self.run.reply else {}


@dataclass(frozen=True)
class SummaryPoint:
    text: str
    sections: tuple[int, ...]         # the sections it rests on, counted from 1
    caveat: str = ""                  # what the sections say about its figures and the text leaves out


@dataclass(frozen=True)
class Brief:
    id: str
    topic: str
    outline: Outline
    sections: tuple[Section, ...]
    summary: tuple[SummaryPoint, ...]
    tokens: dict[str, tuple[int, int]]          # of the outline and the summary; those of a section are in its run
    started_at: datetime
    finished_at: datetime

    @property
    def answered(self) -> int:
        """Questions that the loaded data answers in full."""
        return sum(bool(s.text) and not s.run.reply.partial for s in self.sections)

    @property
    def coverage(self) -> str:
        """How many questions got which kind of answer, in one sentence."""
        numbered = list(enumerate(self.sections, 1))
        partly = [n for n, s in numbered if s.text and s.run.reply.partial]
        from_web = [n for n, s in numbered if not s.text and s.run.reply and s.run.reply.from_web]
        nothing = [n for n, s in numbered if not s.text and n not in from_web]
        said = [f"{self.answered}/{len(numbered)} câu hỏi được trả lời đủ từ dữ liệu đã nạp"]
        said += [f"{len(places)} câu {what} (mục {', '.join(map(str, places))})"
                 for places, what in ((partly, "mới trả lời được một phần"), (from_web, "chỉ có thông tin từ web"),
                                      (nothing, "chưa trả lời được"))
                 if places]
        return f"{'; '.join(said)}."

    @property
    def tokens_in_all(self) -> int:
        spent = (self.tokens, *(s.run.tokens for s in self.sections))
        return sum(read + written for by_model in spent for read, written in by_model.values())


class TopicRefused(ValueError):
    """The loaded data has nothing to say on the topic."""


def as_markdown(brief: Brief) -> str:
    """The brief as a person reads it. Sources are numbered once, in the order they appear."""
    numbers: dict[str, int] = {}
    written = f"Lập ngày {brief.finished_at.astimezone():%d/%m/%Y}. {brief.coverage}"
    parts = [f"# {brief.outline.title}", f"Đề tài: {brief.topic}", written]
    if brief.summary:
        points = (f"- {p.text} (mục {', '.join(map(str, p.sections))})" + (f" Lưu ý: {p.caveat}" if p.caveat else "")
                  for p in brief.summary)
        parts.append("\n".join(["## Tóm tắt\n", *points]))
    parts += [_section(number, section, numbers) for number, section in enumerate(brief.sections, 1)]
    if numbers:
        parts.append("\n".join(["## Nguồn\n", *(f"{n}. {source}" for source, n in numbers.items())]))
    return "\n\n".join(parts) + "\n"


def _section(number: int, section: Section, numbers: dict[str, int]) -> str:
    parts, reply = [f"## {number}. {section.heading}", f"*{section.run.question}*"], section.run.reply
    if reply is None:
        return "\n\n".join([*parts, f"**Chưa trả lời được:** {section.run.stopped}."])
    if reply.lines:
        parts.append(section.text.strip())
    if reply.from_web:
        parts.append(f"**{FROM_WEB}:** {as_text(reply.from_web)}")
    if not (reply.lines or reply.from_web):
        parts.append("**Chưa có dữ liệu để trả lời.**")
    if reply.notes:
        parts.append("\n".join(f"> {note}  " for note in reply.notes))
    if reply.sources:
        cited = [numbers.setdefault(source, len(numbers) + 1) for source in dict.fromkeys(reply.sources)]
        parts.append(f"Nguồn: {', '.join(f'[{n}]' for n in cited)}")
    return "\n\n".join(parts)
