"""Carry out the waiting index jobs.

upsert embeds the chunks and writes them as points (point id = chunk id, no text in the payload, so a
withdrawal happens in one place, the database); delete removes points; update_payload changes the licence or
retention fields of a version's points. A job that fails stays in the queue with its error."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mi.data_pipeline.application.ports.documents import ChunkForIndex, IndexJob, IndexQueue
from mi.shared.application.ports.embedding import Embedder
from mi.shared.application.ports.vector_index import IndexPoint, VectorIndex
from mi.shared.domain.documents import embedding_text

BATCH = 32


@dataclass
class IndexSummary:
    jobs: int = 0
    points: int = 0
    deleted: int = 0
    failed: int = 0
    skipped: int = 0


def payload_of(c: ChunkForIndex, model: str) -> dict[str, Any]:
    """The fields searches filter by; the collection's payload indexes are in infra/qdrant_init.py."""
    return {
        "chunk_id": str(c.chunk_id), "document_id": str(c.document_id), "version_id": str(c.version_id),
        "chunk_no": c.chunk_no, "tenant_scope": str(c.tenant_id) if c.tenant_id else "shared",
        "dataset_code": c.dataset_code, "source_code": c.source_code, "doc_type": c.doc_type, "title": c.title,
        "canonical_url": c.canonical_url, "published_at": c.published_at.isoformat() if c.published_at else None,
        "language": c.language, "sector_codes": list(c.sector_codes or []), "geo_codes": [], "industry_codes": [],
        "page_from": c.page_from, "page_to": c.page_to, "section_path": list(c.section_path or []),
        "license_status": c.license_status, "content_retention": c.retention, "injection_risk": c.injection_risk,
        "embedding_model": model,
    }


def index_documents(queue: IndexQueue, index: VectorIndex, embedder: Embedder,
                    limit: int | None = None) -> IndexSummary:
    summary = IndexSummary()
    for job in queue.pending(limit):
        try:
            note = _run_job(job, queue, index, embedder, summary)
            queue.done(job.outbox_id, note)
            summary.jobs += 1
        except Exception as exc:  # noqa: BLE001 - recorded with the job, and tried again next time
            queue.failed(job.outbox_id, f"{type(exc).__name__}: {exc}"[:500])
            summary.failed += 1
    return summary


def _run_job(job: IndexJob, queue: IndexQueue, index: VectorIndex, embedder: Embedder,
             summary: IndexSummary) -> str | None:
    """Returns a note for the job's row, if there is something to say."""
    if job.op == "delete" and job.chunk_ids:
        index.delete([str(c) for c in job.chunk_ids])
        summary.deleted += len(job.chunk_ids)
    elif job.op == "update_payload":
        index.set_payload(str(job.version_id), job.payload_patch or {})
    elif job.op == "upsert":
        chunks = queue.chunks(job.chunk_ids)
        usable = [c for c in chunks if c.text and c.may_embed and c.injection_risk != "high"]
        for i in range(0, len(usable), BATCH):
            part = usable[i:i + BATCH]
            vectors = embedder.embed([embedding_text(c.title, c.section_path, c.text or "") for c in part])
            index.upsert([IndexPoint(str(c.chunk_id), v, payload_of(c, embedder.name))
                          for c, v in zip(part, vectors)])
            queue.mark_indexed([c.chunk_id for c in part], embedder.name)
            summary.points += len(part)
        left_out = len(chunks) - len(usable)
        if left_out:
            summary.skipped += left_out
            return f"{left_out} chunks not indexed (no text, embedding not allowed, or risky)"
    return None
