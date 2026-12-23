"""The four Retrieval Gateway tools, as plain functions on a database connection. Draft by Claude, 2026-12-22.

server.py exposes them over MCP; tests call them directly. Every tool:
  * reads only datasets that may be used now (catalog.can_fetch: approved, reviewed, not overdue);
  * runs as mi_app, so row-level security limits rows to shared data and the caller's tenant
    (app.tenant_id, set per connection by the server);
  * returns evidence ids, so every number or passage an agent uses can be cited;
  * respects the dataset's rights: no quote where quoting is not allowed, excerpt-only text
    stays short, metadata-only documents return no text.
Results are plain dicts and lists, ready for JSON.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal
from itertools import zip_longest
from typing import Any
from uuid import UUID

MAX_ROWS = 200
MAX_TEXT = 2000


def _plain(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v) if v != v.to_integral_value() else int(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, UUID):
        return str(v)
    return v


def _rows(cur: Any) -> list[dict[str, Any]]:
    names = [d.name for d in cur.description]
    return [{k: _plain(v) for k, v in zip(names, r)} for r in cur.fetchall()]


def list_datasets(conn: Any, topic: str | None = None) -> list[dict[str, Any]]:
    """Datasets an agent may use now, with what they cover and how they may be cited."""
    sql = """
    SELECT d.dataset_code, d.name, d.description, s.source_code, s.publisher, d.frequency,
           d.content_retention::text AS retention, COALESCE(r.may_quote, false) AS may_quote,
           r.excerpt_max_chars, COALESCE(r.cite_only, false) AS cite_only,
           COALESCE(r.attribution_required, true) AS attribution_required,
           (SELECT min(t.period_start) FROM obs.trade_flows t WHERE t.dataset_id = d.dataset_id AND t.is_latest) AS trade_from,
           (SELECT max(t.period_end) FROM obs.trade_flows t WHERE t.dataset_id = d.dataset_id AND t.is_latest) AS trade_to,
           (SELECT min(o.period_start) FROM obs.indicator_observations o WHERE o.dataset_id = d.dataset_id AND o.is_latest) AS indicator_from,
           (SELECT max(o.period_end) FROM obs.indicator_observations o WHERE o.dataset_id = d.dataset_id AND o.is_latest) AS indicator_to,
           (SELECT count(*) FROM doc.documents x WHERE x.dataset_id = d.dataset_id) AS documents
    FROM catalog.source_datasets d
    JOIN catalog.data_sources s ON s.source_id = d.source_id
    LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
    WHERE catalog.can_fetch(d.dataset_id)
      AND (%(t)s::text IS NULL OR d.dataset_code ILIKE %(p)s OR d.name ILIKE %(p)s OR d.description ILIKE %(p)s)
    ORDER BY d.dataset_code"""
    with conn.cursor() as cur:
        cur.execute(sql, {"t": topic, "p": f"%{topic}%" if topic else None})
        return _rows(cur)


def _dims_filter(dimensions: Any, col: str, params: dict[str, Any]) -> str:
    if dimensions in (None, "", {}):
        return f" AND {col} = '{{}}'::jsonb"
    if dimensions == "any":
        return ""
    if isinstance(dimensions, str):
        dimensions = json.loads(dimensions)
    params["dims"] = json.dumps(dimensions)
    return f" AND {col} @> %(dims)s::jsonb"


def query_metric(conn: Any, metric: str = "trade", *, partner: list[str] | str | None = None,
                 commodity: list[str] | str | None = None, flow: str = "X", period_from: str | None = None,
                 period_to: str | None = None, frequency: str | None = None, dataset: str | None = None,
                 dimensions: Any = None, geo: str | None = None, limit: int = 100,
                 reporter: str = "VNM") -> dict[str, Any]:
    """Numbers with their release and evidence.

    metric "trade": obs.trade_flows, reported by Viet Nam unless reporter names another country (the
    partner mirror: reporter = the partner, partner = VNM; flow M, CIF, is what it bought from Viet Nam,
    flow X, FOB, what it sold to Viet Nam). Any other value is an
    indicator code from ref.indicators (or an external code such as a World Bank series id), read from
    obs.indicator_observations for geo (default VNM).
    dimensions: None means plain values only ({}), "any" means every breakdown, an object such as
    {"ytd_months": 11} keeps rows containing it.
    """
    limit = max(1, min(int(limit), MAX_ROWS))
    params: dict[str, Any] = {"lim": limit + 1}
    if metric == "trade":
        where = " AND t.flow_code = %(flow)s"
        params["flow"] = flow.upper()
        params["rep"] = (reporter or "VNM").upper()
        if partner:
            params["partner"] = [p.upper() for p in ([partner] if isinstance(partner, str) else partner)]
            where += " AND pg.code = ANY(%(partner)s)"
        if commodity:
            params["cmd"] = [c.upper() for c in ([commodity] if isinstance(commodity, str) else commodity)]
            where += " AND c.code = ANY(%(cmd)s)"
        if frequency:
            params["freq"] = frequency.upper()
            where += " AND t.frequency = %(freq)s"
        if period_from:
            params["pf"] = period_from
            where += " AND t.period_end >= %(pf)s::date"
        if period_to:
            params["pt"] = period_to
            where += " AND t.period_start <= %(pt)s::date"
        if dataset:
            params["ds"] = dataset
            where += " AND d.dataset_code = %(ds)s"
        where += _dims_filter(dimensions, "t.dimensions", params)
        sql = f"""
        SELECT d.dataset_code, rg.code AS reporter, pg.code AS partner, pg.name_vi AS partner_name, t.flow_code AS flow,
               c.system_code AS commodity_system, c.code AS commodity, c.name_vi AS commodity_name,
               t.period_start, t.period_end, t.frequency, t.dimensions, t.trade_value_usd AS value_usd,
               t.net_weight_kg, t.qty AS quantity, t.qty_unit_code AS quantity_unit, t.is_preliminary,
               rel.release_date, t.revision_no,
               (SELECT e.evidence_id FROM evidence.evidence_items e
                 WHERE e.kind = 'trade_flow' AND e.target_id = t.flow_id ORDER BY e.created_at DESC LIMIT 1) AS evidence_id
        FROM obs.trade_flows t
        JOIN catalog.source_datasets d ON d.dataset_id = t.dataset_id
        JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id AND rg.code = %(rep)s
        JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
        JOIN ref.classification_codes c ON c.class_id = t.class_id
        JOIN obs.dataset_releases rel ON rel.release_id = t.release_id
        WHERE t.is_latest AND catalog.can_fetch(d.dataset_id){where}
        ORDER BY t.period_start, d.dataset_code, pg.code, c.code, t.dimensions::text
        LIMIT %(lim)s"""
    else:
        params.update({"ind": metric, "geo": (geo or "VNM").upper()})
        where = ""
        if frequency:
            params["freq"] = frequency.upper()
            where += " AND o.frequency = %(freq)s"
        if period_from:
            params["pf"] = period_from
            where += " AND o.period_end >= %(pf)s::date"
        if period_to:
            params["pt"] = period_to
            where += " AND o.period_start <= %(pt)s::date"
        if dataset:
            params["ds"] = dataset
            where += " AND d.dataset_code = %(ds)s"
        where += _dims_filter(dimensions, "o.dimensions", params)
        sql = f"""
        SELECT d.dataset_code, i.indicator_code, i.name_vi AS indicator_name, g.code AS geo,
               o.period_start, o.period_end, o.frequency, o.dimensions, o.value, o.unit_code,
               o.is_estimate, rel.release_date, rel.is_preliminary, o.revision_no,
               (SELECT e.evidence_id FROM evidence.evidence_items e
                 WHERE e.kind = 'observation' AND e.target_id = o.observation_id
                 ORDER BY e.created_at DESC LIMIT 1) AS evidence_id
        FROM obs.indicator_observations o
        JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
        JOIN ref.indicators i ON i.indicator_id = o.indicator_id
        JOIN ref.geographies g ON g.geo_id = o.geo_id AND g.code = %(geo)s
        JOIN obs.dataset_releases rel ON rel.release_id = o.release_id
        WHERE o.is_latest AND catalog.can_fetch(d.dataset_id)
          AND (i.indicator_code = %(ind)s OR %(ind)s IN (SELECT value FROM jsonb_each_text(i.external_codes))){where}
        ORDER BY o.period_start, d.dataset_code
        LIMIT %(lim)s"""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = _rows(cur)
    truncated = len(rows) > limit
    return {"metric": metric, "rows": rows[:limit], "row_count": min(len(rows), limit), "truncated": truncated,
            "note": "value_usd is FOB for exports (flow X) and CIF for imports (flow M), as the reporter records "
                    "it; check reporter and dataset_code before comparing sources" if metric == "trade" else None}


def _chunk_rows(conn: Any, chunk_ids: list[str], as_of: str) -> dict[str, dict[str, Any]]:
    if not chunk_ids:
        return {}
    sql = """
    SELECT c.chunk_id, c.text, c.page_from, c.page_to, c.section_path, x.title, x.canonical_url, x.doc_type,
           x.published_at, d.dataset_code, v.content_retention::text AS retention,
           x.doc_number, doc.legal_status(x.doc_number, %s::date) AS legal_status,
           ls.effective_from, ls.in_force_until, ls.repealed_by, ls.amended_by,
           COALESCE(r.may_quote, false) AS may_quote, r.excerpt_max_chars,
           (SELECT e.evidence_id FROM evidence.evidence_items e WHERE e.kind = 'chunk' AND e.target_id = c.chunk_id
             ORDER BY e.created_at LIMIT 1) AS evidence_id
    FROM doc.document_chunks c
    JOIN doc.document_versions v ON v.version_id = c.version_id AND v.is_current
    JOIN doc.documents x ON x.document_id = v.document_id
    JOIN catalog.source_datasets d ON d.dataset_id = x.dataset_id
    LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
    LEFT JOIN doc.v_legal_status ls ON ls.doc_number = x.doc_number
    WHERE c.chunk_id = ANY(%s::uuid[]) AND catalog.can_fetch(d.dataset_id) AND v.injection_risk <> 'high'"""
    with conn.cursor() as cur:
        cur.execute(sql, (as_of, chunk_ids))
        return {r["chunk_id"]: r for r in _rows(cur)}


AGREEMENT_NAMES = re.compile(r"\b(EVFTA|CPTPP|RCEP|UKVFTA)\b", re.IGNORECASE)
DOC_NUMBERS = re.compile(r"\b(\d{1,4})/(\d{4})/([A-ZĐ]{2,}(?:-[A-ZĐ]{2,})+)")
MAX_RELATED = 2


def _agreements(query: str, agreement: str | None) -> list[str]:
    """Agreements to search, each on its own: the one asked for, or every one the question names."""
    if agreement:
        return [agreement.strip().upper()]
    return list(dict.fromkeys(m.upper() for m in AGREEMENT_NAMES.findall(query)))


def _agreement_documents(conn: Any, agreement: str) -> list[str]:
    return [str(r[0]) for r in conn.execute(
        """SELECT x.document_id FROM doc.documents x JOIN doc.legal_register g ON g.doc_number = x.doc_number
           WHERE upper(g.agreement) = %s""", (agreement,)).fetchall()]


def _related(conn: Any, query: str, hits: list[dict[str, Any]], day: str) -> list[tuple[str, str]]:
    """(doc_number, why) of loaded texts the answer also depends on: named in the question, or amending,
    correcting, or amended by a text already found. A relation counts from the day it takes effect."""
    have = {h["doc_number"] for h in hits if h["doc_number"]}
    want: dict[str, str] = {}
    for n, y, body in DOC_NUMBERS.findall(query):
        want.setdefault(f"{int(n):02d}/{y}/{body}", "named in the question")
    for num in dict.fromkeys(h["doc_number"] for h in hits if h["doc_number"]):
        for from_doc, relation, to_doc in conn.execute(
                """SELECT r.from_doc, r.relation, r.to_doc FROM doc.legal_relations r
                   JOIN doc.legal_register g ON g.doc_number = r.from_doc
                   WHERE r.relation IN ('amends', 'corrects') AND %s IN (r.from_doc, r.to_doc)
                     AND COALESCE(r.effective_on, g.effective_from) <= %s::date
                   ORDER BY r.from_doc""", (num, day)).fetchall():
            if from_doc == num:
                want.setdefault(to_doc, f"{relation[:-1] + 'ed'} by {num}")
            else:
                want.setdefault(from_doc, f"{relation} {num}")
    loaded = {r[0] for r in conn.execute("SELECT DISTINCT doc_number FROM doc.documents WHERE doc_number = ANY(%s)",
                                         (list(want),)).fetchall()}
    return [(n, why) for n, why in want.items() if n not in have and n in loaded][:MAX_RELATED]


def search_documents(conn: Any, client: Any, collection: str, embedder: Any, query: str, k: int = 5,
                     dataset: str | None = None, tenant: str | None = None, as_of: str | None = None,
                     include_expired: bool = False, agreement: str | None = None) -> list[dict[str, Any]]:
    """Hybrid search; the text, rights and evidence come from Postgres, so a withdrawn document
    or a dataset no longer approved drops out even if Qdrant still holds its points.

    Legal texts are checked against doc.legal_register for the day as_of (default today): a text
    already repealed or not yet in force drops out unless include_expired. Each hit says its
    legal_status (in_force, not_yet, expired, unknown when the text is not in the register).

    Agreements: with agreement, or when the question names EVFTA, CPTPP, RCEP or UKVFTA, only that
    agreement's texts are searched; for several, each is searched on its own and the hits take turns,
    so a comparison sees all of them. An agreement with no loaded text falls back to the whole set.
    After the k hits come up to MAX_RELATED more, one passage from each text that amends, corrects or
    is amended by a text found, or that the question names; related says why it is there."""
    from mi.docs.search import search

    k = max(1, min(int(k), 20))
    day = (date.fromisoformat(as_of) if as_of else date.today()).isoformat()

    def look(limit: int, document_ids: list[str] | None = None) -> list[dict[str, Any]]:
        points = search(client, collection, embedder, query, k=min(limit * 3, 60), dataset=dataset, tenant=tenant,
                        document_ids=document_ids)
        rows = _chunk_rows(conn, [str(p.id) for p in points], day)
        out = []
        for p in points:
            r = rows.get(str(p.id))
            if not r or (r["legal_status"] in ("expired", "not_yet") and not include_expired):
                continue
            if len(out) >= limit:
                break
            out.append(_hit(r, float(p.score), day))
        return out

    lists = [look(k, ids) for a in _agreements(query, agreement) if (ids := _agreement_documents(conn, a))]
    if lists:
        turns = [h for group in zip_longest(*lists) for h in group if h]
        hits = turns[:k]
    else:
        hits = look(k)
    for num, why in _related(conn, query, hits, day):
        ids = [str(r[0]) for r in conn.execute("SELECT document_id FROM doc.documents WHERE doc_number = %s",
                                               (num,)).fetchall()]
        hits += [{**h, "related": why} for h in look(1, ids)]
    return hits


def _hit(r: dict[str, Any], score: float, day: str) -> dict[str, Any]:
    text = r["text"] or ""
    if r["retention"] == "excerpt_only":
        text = text[: r["excerpt_max_chars"] or 300]
    return {"chunk_id": r["chunk_id"], "evidence_id": r["evidence_id"], "score": round(score, 4),
            "title": r["title"], "dataset_code": r["dataset_code"], "doc_type": r["doc_type"],
            "pages": [r["page_from"], r["page_to"]], "section": " > ".join(r["section_path"] or []),
            "url": r["canonical_url"], "published_at": r["published_at"], "may_quote": r["may_quote"],
            "doc_number": r["doc_number"], "legal_status": r["legal_status"] if r["doc_number"] else None,
            "status_on": day, "effective_from": r["effective_from"], "in_force_until": r["in_force_until"],
            "repealed_by": r["repealed_by"], "amended_by": r["amended_by"], "related": None,
            "text": text[:MAX_TEXT] if r["retention"] != "metadata_only" else None}


def get_evidence(conn: Any, evidence_id: str) -> dict[str, Any] | None:
    """One evidence row: what it supports, where it came from, and how it may be cited."""
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", evidence_id or ""):
        return None
    sql = """
    SELECT e.evidence_id, e.kind::text AS kind, e.target_id, e.locator, e.quote_excerpt,
           -- evidence is append-only: an address found after loading is on the document or the raw file
           CASE WHEN e.source_url IS NULL OR e.source_url LIKE 'file:%%' THEN COALESCE(
                  (SELECT x.canonical_url FROM doc.document_chunks c JOIN doc.document_versions v USING (version_id)
                    JOIN doc.documents x USING (document_id) WHERE e.kind = 'chunk' AND c.chunk_id = e.target_id),
                  (SELECT a.source_url FROM ingest.raw_assets a WHERE a.raw_asset_id = e.raw_asset_id),
                  e.source_url) ELSE e.source_url END AS source_url,
           e.source_published_at, e.retrieved_at, 
           -- rows written before migration 0015 hold the draft name; they are append-only
           CASE WHEN e.origin_publisher LIKE '%%(VERIFY%%' THEN s.publisher ELSE e.origin_publisher END AS origin_publisher,
           e.origin_title, e.citation_hop, d.dataset_code, d.name AS dataset_name, s.publisher,
           COALESCE(r.may_quote, false) AS may_quote, COALESCE(r.cite_only, false) AS cite_only,
           COALESCE(r.attribution_required, true) AS attribution_required
    FROM evidence.evidence_items e
    JOIN catalog.source_datasets d ON d.dataset_id = e.dataset_id
    JOIN catalog.data_sources s ON s.source_id = d.source_id
    LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
    WHERE e.evidence_id = %s AND catalog.can_fetch(d.dataset_id)"""
    with conn.cursor() as cur:
        cur.execute(sql, (evidence_id,))
        rows = _rows(cur)
        if not rows:
            return None
        ev = rows[0]
        if not ev["may_quote"]:
            ev["quote_excerpt"] = None
        target: dict[str, Any] = {}
        if ev["kind"] == "trade_flow":
            cur.execute("""SELECT t.trade_value_usd AS value_usd, t.net_weight_kg, t.period_start, t.period_end,
                                  t.frequency, t.dimensions, t.is_preliminary, t.is_latest, pg.code AS partner,
                                  c.code AS commodity, c.name_vi AS commodity_name
                           FROM obs.trade_flows t JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
                           JOIN ref.classification_codes c ON c.class_id = t.class_id WHERE t.flow_id = %s""",
                        (ev["target_id"],))
            target = (_rows(cur) or [{}])[0]
        elif ev["kind"] == "chunk":
            cur.execute("""SELECT x.title, c.page_from, c.page_to, c.section_path, v.is_current, x.doc_number,
                                  doc.legal_status(x.doc_number, current_date) AS legal_status_today,
                                  ls.effective_from, ls.in_force_until, ls.repealed_by, ls.amended_by,
                                  (SELECT g.issuer FROM doc.legal_register g WHERE g.doc_number = x.doc_number) AS issuer
                           FROM doc.document_chunks c JOIN doc.document_versions v USING (version_id)
                           JOIN doc.documents x USING (document_id)
                           LEFT JOIN doc.v_legal_status ls ON ls.doc_number = x.doc_number
                           WHERE c.chunk_id = %s""", (ev["target_id"],))
            target = (_rows(cur) or [{}])[0]
        elif ev["kind"] == "observation":
            cur.execute("""SELECT o.value, o.unit_code, o.period_start, o.period_end, o.is_latest
                           FROM obs.indicator_observations o WHERE o.observation_id = %s""", (ev["target_id"],))
            target = (_rows(cur) or [{}])[0]
    ev["target"] = target
    where = target.get("title") or ev["dataset_name"]
    if target.get("doc_number"):
        where = f"{where} (số {target['doc_number']})"
    loc = ev["locator"] or {}
    pages = loc.get("page") or loc.get("page_from")
    ev["citation"] = ", ".join(str(x) for x in [target.get("issuer") or ev["publisher"], where,
                                                f"trang {pages}" if pages else None,
                                                ev["origin_title"],
                                                None if (ev["source_url"] or "").startswith("file:") else ev["source_url"],
                                                f"truy cập {str(ev['retrieved_at'])[:10]}"] if x)
    return ev
