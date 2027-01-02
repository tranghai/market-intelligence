"""Figures copied by hand: the file in the registry, and what the loader refuses."""
import json
import unittest
from datetime import UTC, date, datetime

from mi.data_pipeline.domain.ingestion import RawRecord
from mi.data_pipeline.infrastructure.sources.figures import ReviewedFiguresConnector, months_of
from mi.entrypoints.settings import REGISTRY_DIR
from mi.entrypoints.yaml_files import read_yaml


def parse(page):
    return ReviewedFiguresConnector().parse(RawRecord(page["url"], datetime.now(UTC), "application/json",
                                                      json.dumps(page, default=str).encode(), "x.json"))


class ReviewedFiguresTest(unittest.TestCase):
    def test_periods(self):
        self.assertEqual(months_of("2025"), (date(2025, 1, 1), date(2025, 12, 31), "Y"))
        self.assertEqual(months_of("2026-11"), (date(2026, 11, 1), date(2026, 11, 30), "M"))
        self.assertEqual(months_of("2026-01..2026-11"), (date(2026, 1, 1), date(2026, 11, 30), "M"))

    def test_number_must_be_in_its_sentence(self):
        def page(written, quote):
            return {"url": "https://a", "printed_by": "x", "figures": [
                {"indicator": "PORT_CARGO_TONNES", "period": 2024, "written": written, "times": 1000000, "quote": quote}]}
        good = parse(page("864,4", "ước đạt 864,4 triệu tấn"))
        self.assertEqual([p.value for p in good.indicators], [864_400_000])
        for written in ("846,4", "64,4", "864"):
            bad = parse(page(written, "ước đạt 864,4 triệu tấn"))
            self.assertEqual((bad.indicators, bad.skipped[0]["reason"]), ([], "number_not_in_quote"), written)

    def test_date_of_the_page_is_kept_when_it_shows_one(self):
        figure = {"indicator": "PORT_CARGO_TONNES", "period": 2024, "written": "864", "quote": "864 triệu tấn"}
        page = {"url": "https://a", "printed_by": "x", "figures": [figure]}
        self.assertNotIn("published", parse(page).indicators[0].locator)
        dated = parse({**page, "published": date(2024, 12, 26)}).indicators[0]
        self.assertEqual(dated.locator["published"], "2024-12-26")

    def test_registry_file(self):
        """Every figure is written in its sentence, once for each indicator and period of a dataset."""
        for dataset, pages in read_yaml(REGISTRY_DIR / "sector_figures.yaml").items():
            points = []
            for page in pages:
                out = parse(page)
                self.assertEqual(out.skipped, [], (dataset, page["url"]))
                self.assertLessEqual(max(len(p.locator["quote"]) for p in out.indicators), 200)
                points += [(p.indicator, p.period_start, p.period_end) for p in out.indicators]
            self.assertEqual(len(points), len(set(points)), dataset)


if __name__ == "__main__":
    unittest.main()
