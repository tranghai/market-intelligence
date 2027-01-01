"""Ask one question after another in Vietnamese. A question may lean on the ones before it ("còn sang Đức?").

  python -m mi chat
  python -m mi chat --no-web

Each question has 3 minutes. Every question is kept in the database with its steps, tool calls, sentences and evidence,
for the tenant and user in MI_TENANT_ID and MI_USER_ID (scripts/windows/setup_chat.ps1 fills them in); without them the
chat works but keeps nothing. In the chat:

  /lichsu          the latest questions
  /xem 2           show the answer to question 2 again
  /mo 2            go on with the conversation that question 2 belongs to, also days later
  /moi             start a new conversation
  /nho <điều gì>   remember it for every conversation ("tôi làm xuất khẩu cà phê sang EU"); alone: list the notes
  /quen 1          forget note 1
  /thoat           end

A note only helps to read a question that leaves something open; the chat shows how it was read. It is never a source of
a figure."""
from __future__ import annotations

import argparse
from datetime import date
from uuid import uuid4

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings
from mi.harness.application.ports import Memory, RunStore
from mi.harness.application.reply import Reply, as_text, shown
from mi.harness.application.run_record import PastRun
from mi.harness.domain.follow_up import Turn
from mi.shared.infrastructure.llm.roles import LLMConfigError

HISTORY = 10
REMEMBERED = 3                        # turns a follow-up question may lean on
MOST_NOTES, NOTE_CHARS = 10, 300      # all of them go to the model with every question
COMMANDS = "Lệnh: /lichsu, /xem 2, /mo 2, /moi, /nho, /quen 1, /thoat"
STEPS = {"understand": "hiểu câu hỏi nối tiếp", "route": "phân loại câu hỏi", "plan": "lập phiếu tra số",
         "read": "đọc và tính số", "write": "viết câu trả lời", "check": "kiểm từng số",
         "documents": "tìm và đọc văn bản", "web": "tìm trên trang chính thức"}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-web", action="store_true", help="never search the web, even without an answer")


def run(args: argparse.Namespace, settings: Settings) -> int:
    store = bootstrap.run_store(settings)
    covered = ", ".join(i.name.lower() for i in bootstrap.industries().values())
    print(f"Hỏi về {covered} và quy tắc xuất xứ. {COMMANDS}")
    if store is None:
        print("Chưa lưu lịch sử: thiếu MI_TENANT_ID và MI_USER_ID trong .env (scripts/windows/setup_chat.ps1).")
    chat = Chat(settings, store, bootstrap.memory(settings), web=not args.no_web)
    while (typed := _read()) != "/thoat":
        if typed.startswith("/"):
            chat.command(typed)
        elif typed:
            chat.ask(typed)
    return 0


def _read() -> str:
    try:
        return input("\nBạn: ").strip("\ufeff \t\r\n")    # PowerShell puts U+FEFF before the first line it pipes in
    except (EOFError, KeyboardInterrupt):
        return "/thoat"


class Chat:
    def __init__(self, settings: Settings, store: RunStore | None, memory: Memory | None, *, web: bool):
        """store, memory: None when .env names no tenant and user."""
        self._settings, self._store, self._memory, self._web = settings, store, memory, web
        self._search = bootstrap.search_parts(settings)
        self._start()

    def _start(self) -> None:
        self._conversation, self._turns = str(uuid4()), []

    def ask(self, question: str) -> None:
        notes = self._memory.notes() if self._memory else []
        try:
            with bootstrap.question_graph(self._settings, self._web, self._search, _tell) as graph:
                run = graph.run(self._conversation, question, date.today(), self._turns[-REMEMBERED:], notes)
                if run.reply:
                    self._show(question, run.reply)
                else:
                    print(f"\nKhông trả lời được: {run.stopped}.")
        except LLMConfigError as exc:
            print(f"DỪNG: {exc}")
            return
        print(f"\n({run.seconds:.0f} giây)")
        if self._store:
            self._store.save(run)

    def _show(self, question: str, reply: Reply) -> None:
        if reply.understood and reply.understood != question:
            print(f"\nHiểu là: {reply.understood}")
        if reply.labels:
            print(f"\nNgành: {', '.join(bootstrap.industries()[label].name for label in reply.labels)}")
        print("\n" + shown(reply))
        self._turns.append(Turn(reply.understood or question, as_text(reply.lines)))

    def command(self, typed: str) -> None:
        name, _, rest = typed.partition(" ")
        kept = {"/lichsu": self._history, "/xem": self._show_again, "/mo": self._reopen, "/nho": self._remember,
                "/quen": self._forget}
        if name == "/moi":
            self._start()
            print("Bắt đầu cuộc trò chuyện mới.")
        elif name not in kept:
            print(COMMANDS)
        elif self._store is None or self._memory is None:
            print("Chưa lưu được gì: thiếu MI_TENANT_ID và MI_USER_ID trong .env.")
        else:
            kept[name](rest.strip())

    def _history(self, _: str) -> None:
        for n, past in enumerate(self._store.latest(HISTORY), 1):
            print(f"{n:>3}. {past.asked_at.astimezone():%d/%m %H:%M}  {past.question}  ({past.seconds:.0f} giây)")

    def _show_again(self, number: str) -> None:
        if past := self._past(number):
            print(f"{past.question}\n\n{past.answer}")

    def _reopen(self, number: str) -> None:
        if past := self._past(number):
            self._conversation, self._turns = past.conversation, self._store.turns(past.conversation)
            print("Tiếp tục cuộc trò chuyện:")
            for turn in self._turns:
                print(f"  - {turn.question}")

    def _past(self, number: str) -> PastRun | None:
        """The question with this number in /lichsu."""
        found = self._store.latest(HISTORY)
        if past := _numbered(found, number):
            return past
        print("Không có câu số này. Xem số thứ tự bằng /lichsu.")
        return None

    def _remember(self, text: str) -> None:
        notes = self._memory.notes()
        if not text:
            for n, note in enumerate(notes, 1):
                print(f"{n:>3}. {note.text}")
            print("Ghi thêm: /nho tôi làm xuất khẩu cà phê sang EU")
        elif len(text) > NOTE_CHARS or len(notes) >= MOST_NOTES:
            print(f"Nhớ tối đa {MOST_NOTES} điều, mỗi điều {NOTE_CHARS} ký tự. Bỏ bớt bằng /quen 1.")
        else:
            self._memory.add(text)
            print("Đã nhớ. Xem lại bằng /nho, bỏ bằng /quen.")

    def _forget(self, number: str) -> None:
        if note := _numbered(self._memory.notes(), number):
            self._memory.forget(note)
            print(f"Đã quên: {note.text}")
        else:
            print("Không có điều số này. Xem số thứ tự bằng /nho.")


def _numbered[Item](items: list[Item], number: str) -> Item | None:
    """Counted from 1, as they are listed."""
    return items[int(number) - 1] if number.isdigit() and 1 <= int(number) <= len(items) else None


def _tell(step: str) -> None:
    print(f"  … {STEPS.get(step, step)}", flush=True)
