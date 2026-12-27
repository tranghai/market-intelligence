"""Data quality rules with made-up counts, no database."""
import unittest
from unittest import mock

from mi.data_pipeline.application.quality_checks import LoadedData, run_checks
from mi.data_pipeline.domain.observations import LoadResult
from mi.data_pipeline.domain.quality import QualityRule


def outcomes(rules, kind="trade", result=None, skipped=(), **counts):
    figures = mock.Mock(**{f"{name}.return_value": value for name, value in counts.items()})
    figures.rules.return_value = [QualityRule(*r) for r in rules]
    checks, unknown = run_checks(LoadedData(figures, "ds", "run", kind, result or LoadResult(), list(skipped)))
    return {c.check_code: (c.outcome, c.rows_failed) for c in checks}, unknown


class QualityChecksTest(unittest.TestCase):
    def test_severity_decides_the_outcome(self):
        for severity in ("warn", "fail"):
            got, _ = outcomes([("value_non_negative", severity), ("period_valid", severity)],
                              negative_values=2, reversed_periods=0)
            self.assertEqual(got, {"value_non_negative": (severity, 2), "period_valid": ("pass", 0)})

    def test_revision_jump(self):
        result = LoadResult(revised=3, revision_jumps=[{"old": 100, "new": 105}, {"old": 100, "new": 150},
                                                       {"old": 0, "new": 5}])
        got, _ = outcomes([("revision_jump", "warn", {"max_change_pct": 10})], result=result)
        self.assertEqual(got, {"revision_jump": ("warn", 1)})

    def test_rows_the_source_could_not_use(self):
        skipped = [{"reason": "unknown_group"}, {"reason": "missing_iso"}, {"reason": "unknown_subitem"}]
        got, _ = outcomes([("unmapped_group", "fail"), ("partner_code_known", "fail")], skipped=skipped)
        self.assertEqual(got, {"unmapped_group": ("fail", 1), "partner_code_known": ("fail", 1)})

    def test_rules_of_the_other_kind_and_unknown_rules(self):
        got, unknown = outcomes([("groups_le_total", "warn"), ("not_written_yet", "fail")], kind="indicator")
        self.assertEqual((got, unknown), ({}, ["not_written_yet"]))


if __name__ == "__main__":
    unittest.main()
