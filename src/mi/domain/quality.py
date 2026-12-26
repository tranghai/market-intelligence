"""The outcome of one data quality rule."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class QualityRule:
    """Row of catalog.dq_rules. A failed 'fail' rule rejects the load; a failed 'warn' rule is only recorded."""
    check_code: str
    severity: str                       # warn or fail
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class CheckResult:
    check_code: str
    severity: str
    outcome: str                        # pass, warn or fail
    rows_checked: int
    rows_failed: int
    detail: dict[str, Any]

    @classmethod
    def of(cls, rule: QualityRule, failed: int, checked: int, detail: dict[str, Any] | None = None) -> CheckResult:
        return cls(rule.check_code, rule.severity, "pass" if failed == 0 else rule.severity, checked, failed,
                   detail or {})
