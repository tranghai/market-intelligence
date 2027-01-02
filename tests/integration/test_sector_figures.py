"""The figures of registry/sector_figures.yaml, loaded and read back by the agent for figures, run as mi_app."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

import psycopg
import yaml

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


@unittest.skipUnless(DB_READY, "needs PGDATABASE (a built database)")
class CorrectedFileTest(unittest.TestCase):
    """The file is the whole list. Invented numbers."""

    def setUp(self):
        self.admin, self.ingest = psycopg.connect(), ingest_connection()
        self.addCleanup(self.admin.close)
        self.addCleanup(self.ingest.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        approve(self.admin, "VN_IPOS_FNB_FIGURES")
        self.load(self.figure())

    def figure(self, indicator="FNB_STORE_COUNT", written="300", quote="có 300 quán", **more):
        return {"indicator": indicator, "period": 2031, "written": written, "quote": quote, **more}

    def load(self, *figures, **page):
        file = self.folder / "figures.yaml"
        file.write_text(yaml.safe_dump({"VN_IPOS_FNB_FIGURES": [
            {"url": "https://example.invalid/a", "printed_by": "x", "figures": list(figures), **page}]}),
            encoding="utf-8")
        s = run_dataset(self.ingest, "VN_IPOS_FNB_FIGURES", LocalStore(str(self.folder)), {"files": [str(file)]})
        self.assertTrue(s.ok, s)
        return s.rows_new, s.rows_revised, s.rows_unchanged, s.rows_retired

    def latest(self):
        return self.admin.execute(
            """SELECT i.indicator_code, o.value::int, o.source_locator->>'note', a.source_url, e.locator->>'note'
               FROM obs.indicator_observations o JOIN ref.indicators i USING (indicator_id)
               JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
               JOIN ingest.raw_assets a ON a.raw_asset_id = o.raw_asset_id
               JOIN evidence.evidence_items e ON e.target_id = o.observation_id
               WHERE d.dataset_code = 'VN_IPOS_FNB_FIGURES' AND o.is_latest""").fetchall()

    def test_the_same_file_again_changes_nothing(self):
        self.assertEqual(self.load(self.figure()), (0, 0, 1, 0))

    def test_a_corrected_note_or_page_replaces_the_row(self):
        self.assertEqual(self.load(self.figure(note="Số ước tính.")), (0, 1, 0, 0))
        self.assertEqual(self.load(self.figure(note="Số ước tính."), url="https://example.invalid/b"), (0, 1, 0, 0))
        self.assertEqual(self.latest(), [
            ("FNB_STORE_COUNT", 300, "Số ước tính.", "https://example.invalid/b", "Số ước tính.")])

    def test_a_moved_figure_leaves_its_old_place_and_can_come_back(self):
        self.assertEqual(self.load(self.figure("FNB_REVENUE"))[-1], 1)
        self.assertEqual([row[0] for row in self.latest()], ["FNB_REVENUE"])
        self.assertEqual(self.load(self.figure()), (0, 1, 0, 1))
        self.assertEqual([row[0] for row in self.latest()], ["FNB_STORE_COUNT"])

    def test_a_line_that_cannot_be_read_withdraws_nothing(self):
        self.load(self.figure(), self.figure("FNB_REVENUE"))
        self.assertEqual(self.load(self.figure("FNB_REVENUE"), self.figure(written="301")), (0, 0, 1, 0))
        self.assertEqual(len(self.latest()), 2)


if __name__ == "__main__":
    unittest.main()
