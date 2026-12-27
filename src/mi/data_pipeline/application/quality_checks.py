"""Data quality rules, run after loading and before commit.

The rules come from catalog.dq_rules (the dataset's own plus the global ones). A failed 'fail' rule rejects
the load; 'warn' rules are recorded and the load stays. To add a rule, write a function and list it in CHECKS:
it returns a CheckResult, or None when the rule does not apply to this kind of data."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mi.data_pipeline.application.ports.ingestion import QualityFigures
from mi.data_pipeline.domain.observations import LoadResult
from mi.data_pipeline.domain.quality import CheckResult, QualityRule


@dataclass
class LoadedData:
    """What a rule may look at. kind: 'indicator' or 'trade'."""
    figures: QualityFigures
    dataset_id: Any
    run_id: Any
    kind: str
    result: LoadResult
    skipped_by_source: list[dict[str, Any]]

    def skipped_for(self, reason: str) -> list[dict[str, Any]]:
        return [s for s in self.skipped_by_source if s.get("reason") == reason]


def value_non_negative(rule: QualityRule, data: LoadedData) -> CheckResult:
    except_units = list(rule.params.get("except_units") or []) if data.kind == "indicator" else []
    n = data.figures.negative_values(data.dataset_id, data.run_id, data.kind, except_units)
    return CheckResult.of(rule, n, data.result.written, {"except_units": except_units} if except_units else None)


def unit_present(rule: QualityRule, data: LoadedData) -> CheckResult:
    if data.kind == "trade":
        return CheckResult.of(rule, 0, data.result.written, {"note": "trade values are USD by definition"})
    return CheckResult.of(rule, data.figures.without_unit(data.dataset_id, data.run_id), data.result.written)


def period_valid(rule: QualityRule, data: LoadedData) -> CheckResult:
    return CheckResult.of(rule, data.figures.reversed_periods(data.dataset_id, data.run_id, data.kind),
                          data.result.written)


def provenance(rule: QualityRule, data: LoadedData) -> CheckResult:
    return CheckResult.of(rule, data.figures.without_provenance(data.dataset_id, data.run_id, data.kind),
                          data.result.written)


def one_latest_per_grain(rule: QualityRule, data: LoadedData) -> CheckResult:
    return CheckResult.of(rule, data.figures.several_latest(data.dataset_id, data.kind), data.result.written)


def revision_jump(rule: QualityRule, data: LoadedData) -> CheckResult:
    limit = float(rule.params.get("max_change_pct", 10)) / 100
    jumps = [j for j in data.result.revision_jumps
             if j["old"] not in (None, 0) and j["new"] is not None
             and abs(float(j["new"]) / float(j["old"]) - 1) > limit]
    examples = [{k: str(v) for k, v in j.items()} for j in jumps[:5]]
    return CheckResult.of(rule, len(jumps), data.result.revised, {"examples": examples})


def preview_cap_not_hit(rule: QualityRule, data: LoadedData) -> CheckResult:
    hits = data.skipped_for("preview_truncated")
    return CheckResult.of(rule, len(hits), data.result.written, {"calls_cut_off": hits[:5]})


def unmapped_group(rule: QualityRule, data: LoadedData) -> CheckResult:
    miss = data.skipped_for("unknown_group")
    return CheckResult.of(rule, len(miss), data.result.written + len(miss), {"examples": miss[:5]})


def groups_le_total(rule: QualityRule, data: LoadedData) -> CheckResult | None:
    if data.kind != "trade":
        return None
    tolerance = float(rule.params.get("tolerance_pct", 0.5)) / 100
    checked, over, examples = data.figures.groups_over_total(data.dataset_id, data.run_id, tolerance)
    return CheckResult.of(rule, over, checked, {"examples": examples[:5]})


def partner_code_known(rule: QualityRule, data: LoadedData) -> CheckResult:
    miss = [s for s in data.result.skipped if s["reason"] in ("unknown_reporter", "unknown_partner")]
    miss += data.skipped_for("missing_iso")
    return CheckResult.of(rule, len(miss), data.result.written + len(miss), {"examples": miss[:5]})


def single_country(rule: QualityRule, data: LoadedData) -> CheckResult:
    n = (data.figures.outside_country(data.dataset_id, data.run_id, rule.params.get("geo", "VNM"))
         if data.kind == "indicator" else 0)
    return CheckResult.of(rule, n, data.result.written)


CHECKS: dict[str, Callable[[QualityRule, LoadedData], CheckResult | None]] = {
    f.__name__: f for f in (value_non_negative, unit_present, period_valid, provenance, one_latest_per_grain,
                            revision_jump, preview_cap_not_hit, unmapped_group, groups_le_total,
                            partner_code_known, single_country)}


def run_checks(data: LoadedData) -> tuple[list[CheckResult], list[str]]:
    """(results, codes of rules that have no function here)."""
    results: list[CheckResult] = []
    unknown: list[str] = []
    for rule in data.figures.rules(data.dataset_id):
        check = CHECKS.get(rule.check_code)
        if check is None:
            unknown.append(rule.check_code)
        elif (found := check(rule, data)) is not None:
            results.append(found)
    return results, unknown
