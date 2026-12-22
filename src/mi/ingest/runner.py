"""Run one dataset end to end. Draft by Claude, 2026-12-21.

  1. Read the dataset, its access policy, rights and connector from catalog.*.
  2. Start an ingest.ingestion_jobs + ingestion_runs row.
  3. Stop with NOT_APPROVED unless catalog.can_fetch() says yes.
  4. Fetch through PoliteFetcher; keep each file in the raw bucket and in ingest.raw_assets
     (same content twice is stored once), and log ingest.raw_fetch_events.
  5. Parse and load into obs.* in one transaction, run the DQ rules, and roll back if a
     'fail' rule fails (run state QUARANTINED, DQ_FAIL). A run that skipped rows and kept
     none is QUARANTINED too (NOTHING_LOADED), never PARTIAL_SUCCESS. Skipped rows go to
     ingest.quarantine_records.
  6. Save the cursor in ingest.run_checkpoints and finish the run.
"""
from __future__ import annotations

import importlib
import json
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from mi.connectors.contract import (AccessPolicy, FetchContext, ParsedBatch, RawRecord, Rights,
                                    raw_object_key)
from mi.ingest import dq
from mi.ingest.http import FetchFailed, PoliteFetcher, PolicyBlocked, Transport, urllib_transport
from mi.docs.embed import embedder_name
from mi.docs.load import load_documents
from mi.ingest.loader import LoadResult, load_indicators, load_trades
from mi.ingest.storage import ObjectStore

CONNECTOR_VERSION = "0.2"


@dataclass
class RunSummary:
    dataset_code: str
    run_id: str | None
    state: str
    records_fetched: int = 0
    raw_new: int = 0
    raw_unchanged: int = 0
    rows_new: int = 0
    rows_revised: int = 0
    rows_unchanged: int = 0
    rows_skipped: int = 0
    docs_new: int = 0                 # documents with a new version (new or changed text)
    docs_unchanged: int = 0
    chunks_new: int = 0
    error: str | None = None
    checks: list[dict[str, Any]] = field(default_factory=list)
    checks_not_implemented: list[str] = field(default_factory=list)


def _code_version() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              timeout=5).stdout.strip() or None
    except Exception:
        return None


def _load_dataset(conn: Any, dataset_code: str) -> dict[str, Any]:
    row = conn.execute("""
        SELECT d.dataset_id, d.dataset_code, s.source_code, d.content_retention::text,
               c.connector_class, c.config, c.secret_ref,
               p.allow_domains, p.respect_robots, p.min_interval_s, p.daily_quota, p.user_agent, p.max_bytes,
               r.may_store_raw, r.may_transform, r.may_embed, r.may_quote, r.excerpt_max_chars, r.cite_only
        FROM catalog.source_datasets d
        JOIN catalog.data_sources s USING (source_id)
        LEFT JOIN catalog.connector_configs c ON c.dataset_id = d.dataset_id
        LEFT JOIN catalog.access_policies p ON p.dataset_id = d.dataset_id
        LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
        WHERE d.dataset_code = %s""", (dataset_code,)).fetchone()
    if row is None:
        raise ValueError(f"unknown dataset {dataset_code}")
    keys = ["dataset_id", "dataset_code", "source_code", "retention", "connector_class", "config", "secret_ref",
            "allow_domains", "respect_robots", "min_interval_s", "daily_quota", "user_agent", "max_bytes",
            "may_store_raw", "may_transform", "may_embed", "may_quote", "excerpt_max_chars", "cite_only"]
    return dict(zip(keys, row))


def _connector(class_path: str) -> Any:
    module, _, name = class_path.partition(":")
    if not module.startswith("mi.connectors."):
        raise ValueError(f"connector {class_path} is outside mi.connectors")
    return getattr(importlib.import_module(module), name)()


def run_dataset(conn: Any, dataset_code: str, store: ObjectStore, transport: Transport = urllib_transport,
                job_type: str = "incremental", sleep: Any = None,
                config_override: dict[str, Any] | None = None) -> RunSummary:
    """conn: psycopg connection (autocommit off), as the table owner or a mi_ingest login.
    config_override: added on top of catalog.connector_configs for this run only, such as
    {"files": [...]} for tables saved by hand."""
    ds = _load_dataset(conn, dataset_code)
    if not ds["connector_class"]:
        raise ValueError(f"{dataset_code} has no connector config")
    dataset_id = ds["dataset_id"]
    job_id = conn.execute("INSERT INTO ingest.ingestion_jobs (dataset_id, job_type) VALUES (%s, %s) RETURNING job_id",
                          (dataset_id, job_type)).fetchone()[0]
    run_id = conn.execute("""INSERT INTO ingest.ingestion_runs (job_id, state, started_at, connector_version, code_version)
                             VALUES (%s, 'RUNNING', now(), %s, %s) RETURNING run_id""",
                          (job_id, CONNECTOR_VERSION, _code_version())).fetchone()[0]
    conn.commit()
    summary = RunSummary(dataset_code, str(run_id), "RUNNING")

    def finish(state: str, error_code: str | None = None, detail: str | None = None) -> RunSummary:
        conn.rollback()
        conn.execute("""UPDATE ingest.ingestion_runs SET state = %s, finished_at = now(), error_code = %s,
                        error_detail = %s, records_fetched = %s, records_loaded = %s, records_quarantined = %s
                        WHERE run_id = %s""",
                     (state, error_code, detail, summary.records_fetched, summary.rows_new + summary.rows_revised,
                      summary.rows_skipped, run_id))
        conn.commit()
        summary.state = state
        summary.error = f"{error_code}: {detail}" if error_code else None
        return summary

    allowed = conn.execute("SELECT catalog.can_fetch(%s)", (dataset_id,)).fetchone()[0]
    if not allowed:
        return finish("FAILED", "NOT_APPROVED", "catalog.can_fetch() is false: approve the dataset first")
    if ds["allow_domains"] is None:
        return finish("FAILED", "NO_ACCESS_POLICY", "catalog.access_policies has no row for this dataset")

    cursor_row = conn.execute("SELECT cursor FROM ingest.run_checkpoints WHERE dataset_id = %s AND scope_key = '*'",
                              (dataset_id,)).fetchone()
    used_today = conn.execute("""SELECT count(*) FROM ingest.raw_fetch_events e
                                 JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id)
                                 WHERE j.dataset_id = %s AND e.fetched_at >= date_trunc('day', now())""",
                              (dataset_id,)).fetchone()[0]
    policy = AccessPolicy(allow_domains=tuple(ds["allow_domains"]), respect_robots=ds["respect_robots"],
                          min_interval_s=float(ds["min_interval_s"]), user_agent=ds["user_agent"],
                          daily_quota=ds["daily_quota"], max_bytes=int(ds["max_bytes"]))
    rights = Rights(ds["may_store_raw"], ds["may_transform"], ds["may_embed"], ds["may_quote"],
                    ds["excerpt_max_chars"], ds["cite_only"])
    config = {**(ds["config"] or {}), **(config_override or {})}
    if ds["secret_ref"]:
        config["secret_ref"] = ds["secret_ref"]          # a name like env:COMTRADE_API_KEY, never the secret
    ctx = FetchContext(run_id=str(run_id), dataset_code=dataset_code, source_code=ds["source_code"], tenant_id=None,
                       cursor=cursor_row[0] if cursor_row else None, policy=policy, retention=ds["retention"],
                       rights=rights, config=config)
    fetcher = PoliteFetcher(policy, transport=transport, used_today=used_today)
    if sleep is not None:
        fetcher.sleep = sleep
    connector = _connector(ds["connector_class"])

    fetched: list[RawRecord] = []
    parsed: list[tuple[ParsedBatch, UUID, date]] = []
    try:
        for rec in connector.fetch(ctx, fetcher):
            summary.records_fetched += 1
            fetched.append(rec)
            asset_id, outcome = _store_raw(conn, store, ds, run_id, rec)
            if outcome == "new":
                summary.raw_new += 1
            else:
                summary.raw_unchanged += 1
            rel_date = (rec.release.release_date if rec.release and rec.release.release_date
                        else rec.fetched_at.astimezone(timezone.utc).date())
            parsed.append((connector.parse(rec), asset_id, rel_date))
            conn.commit()
    except PolicyBlocked as exc:
        conn.rollback()
        conn.execute("""INSERT INTO ingest.raw_fetch_events (run_id, outcome) VALUES (%s, 'blocked_by_policy')""",
                     (run_id,))
        conn.commit()
        return finish("FAILED", "POLICY_BLOCKED", str(exc))
    except FetchFailed as exc:
        conn.rollback()
        conn.execute("""INSERT INTO ingest.raw_fetch_events (run_id, source_url, outcome, http_status)
                        VALUES (%s, %s, 'http_error', %s)""", (run_id, exc.url.split("?")[0], exc.status))
        conn.commit()
        return finish("FAILED", "HTTP_ERROR", str(exc)[:500])

    connector_skips = [s for b, _, _ in parsed for s in b.skipped]
    ind_items = [(pt, a, d) for b, a, d in parsed for pt in b.indicators]
    trade_items = [(pt, a, d) for b, a, d in parsed for pt in b.trades]
    doc_items = [(doc, a, d) for b, a, d in parsed for doc in b.documents]
    try:
        res_i = load_indicators(conn, dataset_id, run_id, ind_items)
        res_t = load_trades(conn, dataset_id, run_id, trade_items)
        res_d = load_documents(conn, dataset_id, doc_items, embedder_name())
        checks: list[dq.CheckResult] = []
        unknown: list[str] = []
        for kind, res in (("indicator", res_i), ("trade", res_t)):
            if kind == "indicator" and not ind_items:
                continue
            # A trade connector whose rows were all skipped still gets its checks run, so a
            # rule such as partner_code_known can fail the run.
            if kind == "trade" and not trade_items and (ind_items or not connector_skips):
                continue
            c, u = dq.run_checks(conn, dataset_id, run_id, kind, res, connector_skips)
            checks += c
            unknown += [x for x in u if x not in unknown]
    except Exception as exc:
        return finish("FAILED", "LOAD_ERROR", f"{type(exc).__name__}: {exc}"[:500])

    load_skips = res_i.skipped + res_t.skipped
    summary.rows_new = res_i.new + res_t.new
    summary.rows_revised = res_i.revised + res_t.revised
    summary.rows_unchanged = res_i.unchanged + res_t.unchanged
    summary.rows_skipped = len(load_skips) + len(connector_skips)
    summary.checks = [c.__dict__ for c in checks]
    summary.checks_not_implemented = unknown
    failed = [c for c in checks if c.outcome == "fail"]
    summary.docs_new, summary.docs_unchanged, summary.chunks_new = res_d.new_versions, res_d.unchanged, res_d.chunks
    written = (summary.rows_new + summary.rows_revised + summary.rows_unchanged
               + summary.docs_new + summary.docs_unchanged)
    nothing_loaded = not failed and written == 0 and summary.rows_skipped > 0
    if failed or nothing_loaded:
        conn.rollback()
        summary.rows_new = summary.rows_revised = 0
        state = "QUARANTINED"
    else:
        conn.commit()
        state = "PARTIAL_SUCCESS" if summary.rows_skipped else "SUCCEEDED"

    # Persist checks and skipped rows whether or not the load was kept.
    for c in checks:
        conn.execute("""INSERT INTO ingest.dq_results (run_id, check_code, outcome, rows_checked, rows_failed, detail)
                        VALUES (%s, %s, %s, %s, %s, %s)""",
                     (run_id, c.check_code, c.outcome, c.rows_checked, c.rows_failed, json.dumps(c.detail, default=str)))
    for s in (load_skips + connector_skips)[:1000]:
        conn.execute("""INSERT INTO ingest.quarantine_records (run_id, reason_code, detail) VALUES (%s, %s, %s)""",
                     (run_id, s.get("reason", "unknown"), json.dumps(s, default=str)))
    if state != "QUARANTINED":
        cursor = connector.get_next_cursor(ctx, fetched)
        conn.execute("""INSERT INTO ingest.run_checkpoints (dataset_id, scope_key, cursor, run_id, updated_at)
                        VALUES (%s, '*', %s, %s, now())
                        ON CONFLICT (dataset_id, scope_key) DO UPDATE
                        SET cursor = EXCLUDED.cursor, run_id = EXCLUDED.run_id, updated_at = now()""",
                     (dataset_id, json.dumps(cursor), run_id))
    conn.commit()
    if failed:
        detail = "; ".join(f"{c.check_code} failed on {c.rows_failed} rows" for c in failed)
        return finish(state, "DQ_FAIL", detail)
    if nothing_loaded:
        return finish(state, "NOTHING_LOADED", f"all {summary.rows_skipped} rows were skipped; see quarantine_records")
    return _done(conn, run_id, summary, state)


def _done(conn: Any, run_id: UUID, summary: RunSummary, state: str) -> RunSummary:
    conn.execute("""UPDATE ingest.ingestion_runs SET state = %s, finished_at = now(), records_fetched = %s,
                    records_loaded = %s, records_quarantined = %s WHERE run_id = %s""",
                 (state, summary.records_fetched, summary.rows_new + summary.rows_revised, summary.rows_skipped, run_id))
    conn.commit()
    summary.state = state
    return summary


def _store_raw(conn: Any, store: ObjectStore, ds: dict[str, Any], run_id: UUID, rec: RawRecord) -> tuple[UUID, str]:
    """Keep the file once per content; return (raw_asset_id, 'new' | 'unchanged')."""
    dataset_id = ds["dataset_id"]
    found = conn.execute("SELECT raw_asset_id FROM ingest.raw_assets WHERE dataset_id = %s AND sha256 = %s",
                         (dataset_id, rec.sha256)).fetchone()
    if found:
        asset_id, outcome = found[0], "unchanged"
        if rec.source_url and not rec.source_url.startswith("file:"):    # its address became known later
            conn.execute("""UPDATE ingest.raw_assets SET source_url = %s WHERE raw_asset_id = %s
                            AND (source_url IS NULL OR source_url LIKE 'file:%%')""", (rec.source_url, asset_id))
    else:
        key = raw_object_key(ds["source_code"], ds["dataset_code"], str(run_id), rec.fetched_at, rec.file_name)
        if ds["may_store_raw"]:
            if not store.exists(key):
                store.put(key, rec.payload, rec.content_type)
        else:
            key = "not-stored/" + key       # rights do not allow keeping the original
        asset_id = conn.execute("""
            INSERT INTO ingest.raw_assets (dataset_id, first_run_id, object_key, sha256, content_type, byte_size,
                                           source_url, http_status, etag, last_modified, fetched_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING raw_asset_id""",
            (dataset_id, run_id, key, rec.sha256, rec.content_type, len(rec.payload), rec.source_url,
             rec.http_status, rec.etag, rec.last_modified, rec.fetched_at)).fetchone()[0]
        outcome = "new"
    conn.execute("""INSERT INTO ingest.raw_fetch_events (run_id, raw_asset_id, source_url, outcome, http_status)
                    VALUES (%s, %s, %s, %s, %s)""",
                 (run_id, asset_id, rec.source_url, outcome, rec.http_status))
    return asset_id, outcome
