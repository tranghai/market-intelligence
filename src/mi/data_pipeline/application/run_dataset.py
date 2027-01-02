"""Run one dataset end to end.

  1. Read the dataset, its access policy, rights and connector from the catalog, and start a run.
  2. Stop with NOT_APPROVED unless the database says the dataset may be fetched.
  3. Fetch through the polite HTTP client. Keep each original file once per content.
  4. Parse, load and check in one transaction, and undo it if a 'fail' rule fails (QUARANTINED, DQ_FAIL).
     A run that skipped rows and kept none is QUARANTINED too (NOTHING_LOADED), never PARTIAL_SUCCESS.
  5. Record the checks and the skipped rows, save the cursor and finish the run.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from mi.data_pipeline.application.load_documents import load_documents
from mi.data_pipeline.application.ports.ingestion import IngestUnitOfWork
from mi.data_pipeline.application.ports.sources import FetchFailed, HttpClientFactory, PolicyBlocked, SourceConnector
from mi.data_pipeline.application.ports.storage import ObjectStore
from mi.data_pipeline.application.quality_checks import LoadedData, run_checks
from mi.data_pipeline.domain.ingestion import (
    DatasetConfig,
    FetchContext,
    ParsedBatch,
    RawRecord,
    RunSummary,
    raw_object_key,
)
from mi.data_pipeline.domain.observations import LoadResult
from mi.data_pipeline.domain.quality import CheckResult
from mi.shared.domain.documents import DocumentLoadResult, is_file_address

CONNECTOR_VERSION = "0.2"
MAX_SKIPPED_KEPT = 1000


@dataclass
class _Fetched:
    records: list[RawRecord]
    batches: list[tuple[ParsedBatch, Any, date]]        # parsed, raw asset id, release date

    def items(self, kind: str) -> list[tuple[Any, Any, date]]:
        """kind: indicators, trades or documents."""
        return [(item, asset, day) for batch, asset, day in self.batches for item in getattr(batch, kind)]

    @property
    def skipped(self) -> list[dict[str, Any]]:
        return [s for batch, _, _ in self.batches for s in batch.skipped]


@dataclass
class _Loaded:
    indicators: LoadResult
    trades: LoadResult
    documents: DocumentLoadResult
    checks: list[CheckResult]
    unknown_rules: list[str]


@dataclass
class DatasetRunner:
    uow: IngestUnitOfWork
    store: ObjectStore
    connector_for: Callable[[str], SourceConnector]     # by the name in the catalog
    http_client: HttpClientFactory
    secret_for: Callable[[str], str | None]             # by the reference in the catalog, e.g. env:COMTRADE_API_KEY
    embedding_model: str
    code_version: str | None = None

    def run(self, dataset_code: str, config_override: dict[str, Any] | None = None,
            job_type: str = "incremental") -> RunSummary:
        """config_override is added on top of the catalog's config for this run only, such as
        {"files": [...]} for tables saved by hand."""
        dataset = self.uow.runs.dataset(dataset_code)
        if not dataset.connector:
            raise ValueError(f"{dataset_code} has no connector config")
        run_id = self.uow.runs.start(dataset.dataset_id, job_type, CONNECTOR_VERSION, self.code_version)
        self.uow.commit()
        summary = RunSummary(dataset_code, str(run_id), "RUNNING")

        if not self.uow.runs.can_fetch(dataset.dataset_id):
            return self._finish(run_id, summary, "FAILED", "NOT_APPROVED",
                                "catalog.can_fetch() is false: approve the dataset first")
        if dataset.policy is None:
            return self._finish(run_id, summary, "FAILED", "NO_ACCESS_POLICY",
                                "catalog.access_policies has no row for this dataset")

        connector = self.connector_for(dataset.connector)
        ctx = self._context(dataset, run_id, connector, config_override or {})
        try:
            fetched = self._fetch(dataset, run_id, ctx, connector, summary)
        except PolicyBlocked as exc:
            self.uow.rollback()
            self.uow.runs.log_fetch(run_id, "blocked_by_policy")
            self.uow.commit()
            return self._finish(run_id, summary, "FAILED", "POLICY_BLOCKED", str(exc))
        except FetchFailed as exc:
            self.uow.rollback()
            self.uow.runs.log_fetch(run_id, "http_error", url=exc.url.split("?")[0], http_status=exc.status)
            self.uow.commit()
            return self._finish(run_id, summary, "FAILED", "HTTP_ERROR", str(exc)[:500])

        try:
            # A file with a line that could not be read is not the whole list: nothing is withdrawn because of it.
            whole_list = getattr(connector, "whole_list", False) and not fetched.skipped
            loaded = self._load(dataset, run_id, fetched, whole_list)
        except Exception as exc:  # noqa: BLE001 - the run must record why it failed
            return self._finish(run_id, summary, "FAILED", "LOAD_ERROR", f"{type(exc).__name__}: {exc}"[:500])
        return self._keep_or_reject(dataset, run_id, ctx, connector, fetched, loaded, summary)

    def _context(self, dataset: DatasetConfig, run_id: Any, connector: SourceConnector,
                 override: dict[str, Any]) -> FetchContext:
        assert dataset.policy is not None
        secret_ref = dataset.secret_ref or getattr(connector, "secret_ref", None)
        return FetchContext(
            run_id=str(run_id), dataset_code=dataset.dataset_code, source_code=dataset.source_code,
            cursor=self.uow.runs.cursor(dataset.dataset_id), policy=dataset.policy, retention=dataset.retention,
            rights=dataset.rights, config={**dataset.config, **override},
            secret=self.secret_for(secret_ref) if secret_ref else None)

    def _fetch(self, dataset: DatasetConfig, run_id: Any, ctx: FetchContext, connector: SourceConnector,
               summary: RunSummary) -> _Fetched:
        http = self.http_client(ctx.policy, self.uow.runs.requests_today(dataset.dataset_id))
        out = _Fetched([], [])
        for record in connector.fetch(ctx, http):
            summary.records_fetched += 1
            out.records.append(record)
            asset_id, is_new = self._keep_original(dataset, run_id, record)
            summary.raw_new += is_new
            out.batches.append((connector.parse(record), asset_id, record.release_date))
            self.uow.commit()
        return out

    def _keep_original(self, dataset: DatasetConfig, run_id: Any, record: RawRecord) -> tuple[Any, bool]:
        """Keep the file once per content; returns (raw asset id, whether it is new)."""
        runs = self.uow.runs
        asset_id = runs.find_asset(dataset.dataset_id, record.sha256)
        is_new = asset_id is None
        if is_new:
            key = raw_object_key(dataset.source_code, dataset.dataset_code, str(run_id), record.fetched_at,
                                 record.file_name)
            if not dataset.rights.may_store_raw:
                key = f"not-stored/{key}"
            elif not self.store.exists(key):
                self.store.put(key, record.payload, record.content_type)
            asset_id = runs.add_asset(dataset.dataset_id, run_id, key, record)
        elif record.source_url and not is_file_address(record.source_url):
            runs.learn_asset_address(asset_id, record.source_url)
        runs.log_fetch(run_id, "new" if is_new else "unchanged", asset_id=asset_id, url=record.source_url,
                       http_status=record.http_status)
        return asset_id, is_new

    def _load(self, dataset: DatasetConfig, run_id: Any, fetched: _Fetched, whole_list: bool) -> _Loaded:
        indicators, trades = fetched.items("indicators"), fetched.items("trades")
        out = _Loaded(
            self.uow.observations.load_indicators(dataset.dataset_id, run_id, indicators, whole_list=whole_list),
            self.uow.observations.load_trades(dataset.dataset_id, run_id, trades),
            load_documents(self.uow.documents, dataset, fetched.items("documents"), self.embedding_model), [], [])
        kinds = []
        if indicators:
            kinds.append(("indicator", out.indicators))
        # Trade rows that were all skipped still get their checks run, so a rule such as
        # partner_code_known can fail the run.
        if trades or (fetched.skipped and not indicators):
            kinds.append(("trade", out.trades))
        for kind, result in kinds:
            checks, unknown = run_checks(LoadedData(self.uow.quality, dataset.dataset_id, run_id, kind, result,
                                                    fetched.skipped))
            out.checks += checks
            out.unknown_rules += [code for code in unknown if code not in out.unknown_rules]
        return out

    def _keep_or_reject(self, dataset: DatasetConfig, run_id: Any, ctx: FetchContext, connector: SourceConnector,
                        fetched: _Fetched, loaded: _Loaded, summary: RunSummary) -> RunSummary:
        numbers = (loaded.indicators, loaded.trades)
        skipped = [s for r in numbers for s in r.skipped] + fetched.skipped
        summary.rows_new = sum(r.new for r in numbers)
        summary.rows_revised = sum(r.revised for r in numbers)
        summary.rows_unchanged = sum(r.unchanged for r in numbers)
        summary.rows_retired = loaded.indicators.retired
        summary.rows_skipped = len(skipped)
        summary.docs_new = loaded.documents.new_versions
        summary.docs_unchanged = loaded.documents.unchanged
        summary.chunks_new = loaded.documents.chunks
        summary.checks = [asdict(c) for c in loaded.checks]
        summary.checks_not_implemented = loaded.unknown_rules

        failed = [c for c in loaded.checks if c.outcome == "fail"]
        found = (summary.rows_new + summary.rows_revised + summary.rows_unchanged
                 + summary.docs_new + summary.docs_unchanged)
        error_code = detail = None
        if failed:
            error_code = "DQ_FAIL"
            detail = "; ".join(f"{c.check_code} failed on {c.rows_failed} rows" for c in failed)
        elif skipped and not found:
            error_code = "NOTHING_LOADED"
            detail = f"all {len(skipped)} rows were skipped; see quarantine_records"
        if error_code:
            self.uow.rollback()
            summary.rows_new = summary.rows_revised = summary.rows_retired = 0
            state = "QUARANTINED"
        else:
            self.uow.commit()
            state = "PARTIAL_SUCCESS" if skipped else "SUCCEEDED"

        # The checks and the skipped rows are recorded whether or not the load was kept.
        self.uow.runs.save_checks(run_id, loaded.checks)
        self.uow.runs.save_skipped(run_id, skipped[:MAX_SKIPPED_KEPT])
        if not error_code:
            self.uow.runs.save_cursor(dataset.dataset_id, run_id, connector.get_next_cursor(ctx, fetched.records))
        self.uow.commit()
        return self._finish(run_id, summary, state, error_code, detail)

    def _finish(self, run_id: Any, summary: RunSummary, state: str, error_code: str | None = None,
                detail: str | None = None) -> RunSummary:
        self.uow.rollback()
        self.uow.runs.finish(run_id, summary, state, error_code, detail)
        self.uow.commit()
        summary.state = state
        summary.error = f"{error_code}: {detail}" if error_code else None
        return summary
