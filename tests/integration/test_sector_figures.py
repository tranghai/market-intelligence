"""The figures of registry/sector_figures.yaml, loaded and read back by the agent for figures, run as mi_app."""
import tempfile
import unittest
from datetime import date

import psycopg

from integration import DB_READY, approve, gateway_connection, ingest_connection, run_dataset
from mi.agents.figures.application.figures_agent import figures_agent
from mi.agents.figures.domain.sector_question import AskedPeriod, SectorPlan
from mi.data_pipeline.infrastructure.storage.local import LocalStore
from mi.entrypoints import bootstrap
from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.settings import REGISTRY_DIR, Settings
from mi.harness.application.agent import Task
from mi.harness.application.policy import AllowedTools, Policy

LOADED = ("VN_PORT_FIGURES", "VN_VPA_CONTAINER_FIGURES", "VN_METRIC_ECOM_FIGURES")


class Reader:
    """Plays the model."""

    def __init__(self, *indicators, months):
        self.plan, self.offered = SectorPlan(indicators, (AskedPeriod(2026, months=months),)), {}

    def plan_sectors(self, question, indicators, today):
        self.offered = indicators
        return self.plan


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class SectorFiguresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        admin, ingest = psycopg.connect(), ingest_connection()
        approve(admin, *LOADED)
        with tempfile.TemporaryDirectory() as folder:
            for code in (*LOADED, "VN_YOUNET_ECOM_FIGURES"):      # the last is not approved: it cannot be loaded
                run_dataset(ingest, code, LocalStore(folder), {"files": [str(REGISTRY_DIR / "sector_figures.yaml")]})
        admin.close()
        ingest.close()

    def ask(self, reader, *labels):
        gateway = Gateway(Settings.from_env({"MI_EMBEDDER": "hash"}), connect=gateway_connection)
        self.addCleanup(lambda: gateway._open and gateway._open.close())
        self.budget = gateway.budget
        tools = AllowedTools(gateway, Policy(bootstrap.agent_manifest("figures"), lambda *breach: self.fail(breach)))
        agent, task = figures_agent(tools, reader), Task("?", "?", date(2026, 12, 31), dict.fromkeys(labels, ""))
        return agent.steps[1](task, agent.steps[0](task, None))

    def test_two_industries_in_one_question(self):
        reader = Reader("PORT_CONTAINER_TEU", "ECOM_PLATFORM_SALES", months=9)
        reply = self.ask(reader, "MARITIME", "ECOMMERCE")
        self.assertEqual(reply.lines, [
            "- Sản lượng container thông qua cảng, 9 tháng đầu năm 2026: 27,54 triệu TEU, tăng 9% so với cùng kỳ "
            "(Cục Hàng hải và Đường thủy Việt Nam; Số ước tính).",
            "- Doanh số trên sàn TMĐT, 9 tháng đầu năm 2026: 442 nghìn tỷ đồng, tăng 44,47% so với cùng kỳ (Metric)."])
        self.assertEqual(len(reply.sources), 2)
        self.assertTrue(all("https://" in source for source in reply.sources), reply.sources)

    def test_a_growth_is_not_offered_alone_and_nothing_of_another_industry_is(self):
        reader = Reader("PORT_CONTAINER_TEU", months=11)
        self.ask(reader, "MARITIME")
        self.assertIn("PORT_CONTAINER_TEU", reader.offered)
        self.assertFalse([code for code, i in reader.offered.items() if "GROWTH" in code or "MARITIME" not in i.sectors])
        self.assertEqual(reader.offered["PORT_CONTAINER_TEU"].growth, "PORT_CONTAINER_GROWTH")


if __name__ == "__main__":
    unittest.main()
