"""Whether the loaded data can answer a question of an outline, before anyone looks for the answer.

Only questions about foreign trade are checked: what they may ask is fixed by the Customs tables. The other industries
have a short list of indicators, and the agent for figures says itself which one is missing."""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date

from mi.shared.domain.legal import agreements_in

_TRADE = re.compile(r"xuất khẩu|nhập khẩu|cán cân thương mại|(?:xuất|nhập) siêu", re.I)
_TEXTS = re.compile(r"quy tắc xuất xứ|C/O|thông tư|hiệp định", re.I)
_SERIES = re.compile(r"(?:theo|từng|mỗi|hàng|qua các|giữa các) (?:từng )?(?:tháng|quý)|(?:tháng|quý) nào"
                     r"|quý (?:[1-4]|I{1,3}V?|IV)\b", re.I)
_MONTHS = re.compile(r"\btháng\b", re.I)
# Capital letters that name no goods or market.
_KNOWN = re.compile(r"\b(?:Việt Nam|FDI|USD|HS|FOB|CIF|Cục Hải quan|Hải quan)\b")
_NAME = re.compile(r"[^\W\d_]+(?: [^\W\d_]+)*")


def cannot_be_answered(question: str, goods: Sequence[str], markets: Sequence[str], until: date | None,
                       most_pairs: int) -> list[str]:
    """Why not, in words the planning model can act on; empty when it can. goods, markets: those of the data, as the
    question writes them. until: the last day of the trade figures."""
    if not _TRADE.search(question) or _TEXTS.search(question) or agreements_in(question):
        return []
    found = []
    if _SERIES.search(question):
        found.append("hỏi theo từng tháng hay quý; chỉ hỏi được N tháng đầu năm cộng dồn, hoặc một tháng")
    if unknown := _names_besides(question, [*goods, *markets]):
        found.append(f"dữ liệu không có {', '.join(unknown)}; chỉ có nhóm hàng của Hải quan và từng nước")
    if max(len(goods), 1) * max(len(markets), 1) > most_pairs:
        found.append(f"nêu tên quá {most_pairs} cặp mặt hàng và thị trường; hãy hỏi những nhóm hàng hay thị trường lớn "
                     "nhất")
    if until and until.month < 12 and str(until.year) in question and not _MONTHS.search(question):
        found.append(f"năm {until.year} mới có số đến tháng {until.month}; hãy hỏi “{until.month} tháng đầu năm "
                     f"{until.year}”")
    return found


def _names_besides(question: str, known: Sequence[str]) -> list[str]:
    """Names with a capital letter that are not among the known ones."""
    rest = _KNOWN.sub(",", question)
    for name in sorted(known, key=len, reverse=True):
        rest = re.sub(re.escape(name), ",", rest, flags=re.I)
    names = []
    for start, words in ((m.start(), m[0].split()) for m in _NAME.finditer(rest)):
        if start == 0 or rest[:start].rstrip().endswith((".", "?", ":")):
            words = words[1:]                          # a sentence begins with a capital letter anyway
        names += [w for w in words if w[0].isupper()]
    return list(dict.fromkeys(names))
