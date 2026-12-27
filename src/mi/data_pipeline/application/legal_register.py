"""Load the register of legal texts: which text amends or repeals which, and from when.

A text removed from the file stays in the database (a register keeps history); the relations of the texts in
the file are replaced each time."""
from __future__ import annotations

from typing import Any

from mi.data_pipeline.application.ports.documents import LegalRegister
from mi.shared.domain.legal import check_register


def load_register(register: LegalRegister, texts: list[dict[str, Any]]) -> tuple[int, int]:
    """Returns (texts, relations)."""
    check_register(texts)
    for text in texts:
        register.save(text)
    relations = 0
    for text in texts:                 # after every text is there, because a relation points at two of them
        rows = text.get("relations") or []
        register.replace_relations(text["doc_number"], rows)
        relations += len(rows)
    register.commit()
    return len(texts), relations
