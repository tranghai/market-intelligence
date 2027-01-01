"""The gateway through MCP, with a small server in a process of its own."""
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableLambda

from mi.harness.application.ports import GatewayUnavailable, ToolFailed
from mi.harness.infrastructure.mcp.gateway_client import McpGateway

HERE = Path(__file__).parent


class McpGatewayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gateway = McpGateway([sys.executable, "tiny_mcp_server.py"], HERE, os.environ)

    def test_results_come_back_as_the_tool_returned_them(self):
        self.assertEqual(self.gateway.call("ports", country="VNM", limit=1), [{"name": "Cát Lái", "country": "VNM"}])
        self.assertIsNone(self.gateway.call("port", name="x"))

    def test_the_server_says_why_it_could_not_run_a_tool(self):
        with self.assertRaisesRegex(ToolFailed, "^không có nước này$"):
            self.gateway.call("ports", country="?")
        with self.assertRaisesRegex(ToolFailed, "valid integer"):
            self.gateway.call("ports", country="VNM", limit="nhiều")
        with self.assertRaisesRegex(ToolFailed, "no tool drop_table"):
            self.gateway.call("drop_table")

    def test_agents_may_call_it_side_by_side(self):
        with ThreadPoolExecutor(8) as pool:
            found = list(pool.map(lambda n: self.gateway.call("ports", country=str(n), limit=1)[0]["country"], range(20)))
        self.assertEqual(found, [str(n) for n in range(20)])

    def test_a_server_that_dies_is_said_and_started_again(self):
        with self.assertRaises(GatewayUnavailable):
            self.gateway.call("crash")
        self.assertEqual(len(self.gateway.call("ports", country="VNM")), 2)

    def test_a_server_that_does_not_start_is_said(self):
        with self.assertRaisesRegex(GatewayUnavailable, "không mở được"):
            McpGateway([sys.executable, "no_such_file.py"], HERE, os.environ).call("ports", country="VNM")

    def test_the_call_is_not_traced_a_second_time(self):
        """TracedTools records it without the text of web pages; the adapter would record all of it."""
        seen = []

        class Trace(BaseCallbackHandler):
            def on_tool_start(self, serialized, *args, **kwargs):
                seen.append(serialized["name"])
        RunnableLambda(lambda country: self.gateway.call("ports", country=country)).invoke("VNM", {"callbacks": [Trace()]})
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
