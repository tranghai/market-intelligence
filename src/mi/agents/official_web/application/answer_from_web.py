"""The way out when the loaded data has no answer: a few pages from reviewed sites, shown apart from everything else.

Nothing here reaches a calculation: the model only writes, and every number must stand in the excerpt it names.
The excerpts are gone once the answer is written; the page itself is linked."""
from __future__ import annotations

from collections.abc import Callable

from mi.agents.evidence.application.checked_draft import checked_draft, evidence_of
from mi.agents.evidence.domain.passages import Passage
from mi.agents.official_web.application.ports import WebWriter
from mi.harness.application.ports import GatewayTools
from mi.harness.application.reply import Reply


def web_search(gateway: GatewayTools, writer: WebWriter) -> Callable[[str], Reply]:
    def web(question: str) -> Reply:
        return answer_from_web(gateway, writer, question)
    return web


def answer_from_web(gateway: GatewayTools, writer: WebWriter, question: str) -> Reply:
    try:
        pages = gateway.call("search_web", query=question)
    except RuntimeError as exc:                        # refused by the catalog, or the search engine failed
        return Reply([], [f"Không tìm được trên web: {exc}."], [])
    passages = [Passage(p["evidence_id"], None, p["title"], p["domain"], p["text"]) for p in pages]
    if not passages:
        return Reply([], ["Đã tìm trên các trang chính thức nhưng không có trang nào phù hợp."], [])
    # The year in the question proves nothing about the page: the period must be in the excerpt as well.
    draft, rejected = checked_draft(writer.write_from_web, question, passages)
    if not draft:
        return Reply([], ["Đã tìm trên các trang chính thức nhưng không thấy câu trả lời."], [], rejected)
    used = [passages[n] for n in dict.fromkeys(n - 1 for s in draft for n in s.claims)]
    sources = [gateway.call("get_evidence", evidence_id=p.evidence_id)["citation"] for p in used]
    return Reply([], [], sources, rejected, from_web=[s.text for s in draft],
                 evidence=evidence_of(draft, passages))
