"""What an agent is refused, and what is reported about it."""
import unittest

from mi.harness.application.policy import AllowedTools, OverBudget, Policy, ToolRefused
from mi.harness.domain.manifest import AgentManifest


class FakeGateway:
    def __init__(self):
        self.called = []

    def call(self, tool, **args):
        self.called.append(tool)


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.alarms, self.gateway = [], FakeGateway()
        manifest = AgentManifest("maritime", "worker", ["query_metric"], max_tool_calls=2, max_tokens=100)
        self.policy = Policy(manifest, lambda kind, detail: self.alarms.append((kind, detail)))
        self.tools = AllowedTools(self.gateway, self.policy)

    def test_a_tool_that_is_not_in_the_manifest_is_reported_and_not_run(self):
        with self.assertRaisesRegex(ToolRefused, "maritime may not call search_web"):
            self.tools.call("search_web", query="?")
        self.assertEqual(self.gateway.called, [])
        self.assertEqual(self.alarms, [("allowlist_block", {"agent": "maritime", "tool": "search_web"})])

    def test_calls_stop_at_the_limit(self):
        self.tools.call("query_metric")
        self.tools.call("query_metric")
        with self.assertRaisesRegex(OverBudget, "maritime đã dùng hết 2 lượt gọi công cụ"):
            self.tools.call("query_metric")
        self.assertEqual((len(self.gateway.called), self.alarms[0][0]), (2, "budget_pause"))

    def test_a_model_is_not_asked_once_the_tokens_are_used_up(self):
        self.policy.add_tokens(99)
        self.policy.start_model()
        self.policy.add_tokens(30)
        with self.assertRaisesRegex(OverBudget, "100 token"):
            self.policy.start_model()
        self.assertEqual(self.alarms, [("budget_pause", {"agent": "maritime", "unit": "token", "used": 129, "limit": 100})])


if __name__ == "__main__":
    unittest.main()
