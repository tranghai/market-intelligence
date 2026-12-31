"""Ask one question after another in Vietnamese. A question may lean on the ones before it ("còn sang Đức?").

  python -m mi chat
  python -m mi chat --no-web

Each question has 3 minutes. Every question is kept in the database with its steps, tool calls, sentences and evidence,
for the tenant and user in MI_TENANT_ID and MI_USER_ID (scripts/windows/setup_chat.ps1 fills them in); without them the
chat works but keeps nothing. In the chat: /lichsu lists the latest questions, /xem 2 shows an answer again, /moi starts
a new conversation, /thoat ends."""
from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
from uuid import uuid4

from mi.entrypoints import bootstrap
from mi.entrypoints.settings import Settings
from mi.harness.application.ports import ModelUnavailable, RunStore
from mi.harness.application.reply import Reply, as_text, shown
from mi.harness.application.run_record import FinishedRun
from mi.harness.domain.follow_up import Turn
from mi.shared.infrastructure.llm.roles import LLMConfigError

HISTORY = 10
REMEMBERED = 3                        # turns a follow-up question may lean on
STEPS = {"understand": "hiểu câu hỏi nối tiếp", "route": "phân loại câu hỏi", "plan": "lập phiếu tra số",
         "read": "đọc và tính số", "write": "viết câu trả lời", "check": "kiểm từng số",
         "documents": "tìm và đọc văn bản", "web": "tìm trên trang chính thức"}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--no-web", action="store_true", help="never search the web, even without an answer")


def run(args: argparse.Namespace, settings: Settings) -> int:
    store = bootstrap.run_store(settings)
    covered = ", ".join(i.name.lower() for i in bootstrap.industries().values())
    print(f"Hỏi về {covered} và quy tắc xuất xứ. Lệnh: /lichsu, /xem 2, /moi, /thoat")
    if store is None:
        print("Chưa lưu lịch sử: thiếu MI_TENANT_ID và MI_USER_ID trong .env (scripts/windows/setup_chat.ps1).")
    chat = Chat(settings, store, web=not args.no_web)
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
    def __init__(self, settings: Settings, store: RunStore | None, *, web: bool):
        self._settings, self._store, self._web = settings, store, web
        self._search = bootstrap.search_parts(settings)
        self._start()

    def _start(self) -> None:
        self._conversation, self._turns = str(uuid4()), []

    def ask(self, question: str) -> None:
        started, reply, stopped = datetime.now(UTC), None, None
        try:
            with bootstrap.question_graph(self._settings, self._web, self._search, _tell) as graph:
                try:
                    reply = graph.answer(question, date.today(), self._turns[-REMEMBERED:])
                    self._show(question, reply)
                except ModelUnavailable as exc:
                    stopped = str(exc)
                    print(f"\nKhông trả lời được: {exc}.")
                finished = datetime.now(UTC)
        except LLMConfigError as exc:
            print(f"DỪNG: {exc}")
            return
        print(f"\n({(finished - started).total_seconds():.0f} giây)")
        if self._store:
            self._store.save(FinishedRun(self._conversation, question, reply, stopped, graph.steps, graph.tokens(),
                                         started, finished))

    def _show(self, question: str, reply: Reply) -> None:
        if reply.understood and reply.understood != question:
            print(f"\nHiểu là: {reply.understood}")
        if reply.labels:
            print(f"\nNgành: {', '.join(bootstrap.industries()[label].name for label in reply.labels)}")
        print("\n" + shown(reply))
        self._turns.append(Turn(reply.understood or question, as_text(reply.lines)))

    def command(self, typed: str) -> None:
        name, _, number = typed.partition(" ")
        if name == "/moi":
            self._start()
            print("Bắt đầu cuộc trò chuyện mới.")
        elif name in ("/lichsu", "/xem") and self._store is None:
            print("Chưa lưu lịch sử.")
        elif name == "/lichsu":
            for n, past in enumerate(self._store.latest(HISTORY), 1):
                print(f"{n:>3}. {past.asked_at.astimezone():%d/%m %H:%M}  {past.question}  ({past.seconds:.0f} giây)")
        elif name == "/xem" and number.isdigit() and 1 <= int(number) <= HISTORY:
            past = self._store.latest(int(number))
            print(f"{past[-1].question}\n\n{past[-1].answer}" if len(past) == int(number) else "Không có câu số này.")
        else:
            print("Lệnh: /lichsu, /xem 2, /moi, /thoat")


def _tell(step: str) -> None:
    print(f"  … {STEPS.get(step, step)}", flush=True)
