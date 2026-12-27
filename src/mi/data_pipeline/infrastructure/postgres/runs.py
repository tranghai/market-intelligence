"""catalog.* lookups and the ingest.* tables: runs, raw files, checks, skipped rows, checkpoints."""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from psycopg import Connection

from mi.data_pipeline.domain.access import AccessPolicy, Rights
from mi.data_pipeline.domain.ingestion import DatasetConfig, RawRecord, RunSummary
from mi.data_pipeline.domain.quality import CheckResult


class PostgresRuns:
    def __init__(self, conn: Connection):
        self._conn = conn

    def dataset(self, dataset_code: str) -> DatasetConfig:
        row = self._conn.execute("""
            SELECT d.dataset_id, d.dataset_code, s.source_code, d.content_retention::text,
                   c.connector_class, c.config, c.secret_ref,
                   p.allow_domains, p.respect_robots, p.min_interval_s, p.user_agent, p.daily_quota, p.max_bytes,
                   COALESCE(r.may_store_raw, false), COALESCE(r.may_transform, false), COALESCE(r.may_embed, false),
                   COALESCE(r.may_quote, false), COALESCE(r.excerpt_max_chars, 300), COALESCE(r.cite_only, false)
            FROM catalog.source_datasets d
            JOIN catalog.data_sources s USING (source_id)
            LEFT JOIN catalog.connector_configs c ON c.dataset_id = d.dataset_id
            LEFT JOIN catalog.access_policies p ON p.dataset_id = d.dataset_id
            LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
            WHERE d.dataset_code = %s""", (dataset_code,)).fetchone()
        if row is None:
            raise ValueError(f"unknown dataset {dataset_code}")
        dataset_id, code, source, retention, connector, config, secret_ref = row[:7]
        domains, robots, interval, agent, quota, max_bytes = row[7:13]
        policy = None if domains is None else AccessPolicy(tuple(domains), robots, float(interval), agent, quota,
                                                           int(max_bytes))
        return DatasetConfig(dataset_id, code, source, retention, connector, config or {}, secret_ref, policy,
                             Rights(*row[13:]))

    def can_fetch(self, dataset_id: UUID) -> bool:
        return self._conn.execute("SELECT catalog.can_fetch(%s)", (dataset_id,)).fetchone()[0]

    def approved_api_datasets(self) -> list[str]:
        return [r[0] for r in self._conn.execute(
            """SELECT dataset_code FROM catalog.source_datasets
               WHERE access_method = 'api' AND catalog.can_fetch(dataset_id) ORDER BY dataset_code""").fetchall()]

    def start(self, dataset_id: UUID, job_type: str, connector_version: str, code_version: str | None) -> UUID:
        job_id = self._conn.execute(
            "INSERT INTO ingest.ingestion_jobs (dataset_id, job_type) VALUES (%s, %s) RETURNING job_id",
            (dataset_id, job_type)).fetchone()[0]
        return self._conn.execute(
            """INSERT INTO ingest.ingestion_runs (job_id, state, started_at, connector_version, code_version)
               VALUES (%s, 'RUNNING', now(), %s, %s) RETURNING run_id""",
            (job_id, connector_version, code_version)).fetchone()[0]

    def finish(self, run_id: UUID, summary: RunSummary, state: str, error_code: str | None = None,
               detail: str | None = None) -> None:
        self._conn.execute(
            """UPDATE ingest.ingestion_runs SET state = %s, finished_at = now(), error_code = %s, error_detail = %s,
                      records_fetched = %s, records_loaded = %s, records_quarantined = %s WHERE run_id = %s""",
            (state, error_code, detail, summary.records_fetched, summary.rows_new + summary.rows_revised,
             summary.rows_skipped, run_id))

    def cursor(self, dataset_id: UUID) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT cursor FROM ingest.run_checkpoints WHERE dataset_id = %s AND scope_key = '*'",
            (dataset_id,)).fetchone()
        return row[0] if row else None

    def save_cursor(self, dataset_id: UUID, run_id: UUID, cursor: dict[str, Any]) -> None:
        self._conn.execute(
            """INSERT INTO ingest.run_checkpoints (dataset_id, scope_key, cursor, run_id, updated_at)
               VALUES (%s, '*', %s, %s, now())
               ON CONFLICT (dataset_id, scope_key) DO UPDATE
               SET cursor = EXCLUDED.cursor, run_id = EXCLUDED.run_id, updated_at = now()""",
            (dataset_id, json.dumps(cursor), run_id))

    def requests_today(self, dataset_id: UUID) -> int:
        return self._conn.execute(
            """SELECT count(*) FROM ingest.raw_fetch_events e
               JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id)
               WHERE j.dataset_id = %s AND e.fetched_at >= date_trunc('day', now())""", (dataset_id,)).fetchone()[0]

    def find_asset(self, dataset_id: UUID, sha256: str) -> UUID | None:
        row = self._conn.execute("SELECT raw_asset_id FROM ingest.raw_assets WHERE dataset_id = %s AND sha256 = %s",
                                 (dataset_id, sha256)).fetchone()
        return row[0] if row else None

    def add_asset(self, dataset_id: UUID, run_id: UUID, object_key: str, record: RawRecord) -> UUID:
        return self._conn.execute(
            """INSERT INTO ingest.raw_assets (dataset_id, first_run_id, object_key, sha256, content_type, byte_size,
                                              source_url, http_status, etag, last_modified, fetched_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING raw_asset_id""",
            (dataset_id, run_id, object_key, record.sha256, record.content_type, len(record.payload),
             record.source_url, record.http_status, record.etag, record.last_modified,
             record.fetched_at)).fetchone()[0]

    def learn_asset_address(self, asset_id: UUID, url: str) -> None:
        self._conn.execute("""UPDATE ingest.raw_assets SET source_url = %s WHERE raw_asset_id = %s
                              AND (source_url IS NULL OR source_url LIKE 'file:%%')""", (url, asset_id))

    def log_fetch(self, run_id: UUID, outcome: str, *, asset_id: UUID | None = None, url: str | None = None,
                  http_status: int | None = None) -> None:
        self._conn.execute(
            """INSERT INTO ingest.raw_fetch_events (run_id, raw_asset_id, source_url, outcome, http_status)
               VALUES (%s, %s, %s, %s, %s)""", (run_id, asset_id, url, outcome, http_status))

    def save_checks(self, run_id: UUID, checks: list[CheckResult]) -> None:
        for c in checks:
            self._conn.execute(
                """INSERT INTO ingest.dq_results (run_id, check_code, outcome, rows_checked, rows_failed, detail)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (run_id, c.check_code, c.outcome, c.rows_checked, c.rows_failed, json.dumps(c.detail, default=str)))

    def save_skipped(self, run_id: UUID, skipped: list[dict[str, Any]]) -> None:
        for s in skipped:
            self._conn.execute(
                "INSERT INTO ingest.quarantine_records (run_id, reason_code, detail) VALUES (%s, %s, %s)",
                (run_id, s.get("reason", "unknown"), json.dumps(s, default=str)))
