"""UN Comtrade: requests and answers."""
import json
import unittest
from datetime import UTC, date, datetime

from mi.data_pipeline.application.ports.sources import Response
from mi.data_pipeline.domain.ingestion import RawRecord, Release
from mi.data_pipeline.infrastructure.sources.comtrade import ComtradeConnector


class ComtradeParseTest(unittest.TestCase):
    def parse(self, rows):
        rec = RawRecord(source_url="https://comtradeapi.un.org/x", fetched_at=datetime.now(UTC),
                        content_type="application/json", payload=json.dumps({"data": rows}).encode(),
                        file_name="x.json", http_status=200, release=Release(date.today(), "2023"),
                        meta={"period": 2023, "preview": True, "max_records": 500})
        return ComtradeConnector().parse(rec)

    def row(self, **kw):
        base = {"reporterCode": 704, "reporterISO": None, "partnerCode": 699, "partnerISO": None,
                "flowCode": "X", "cmdCode": "0901", "period": "2023", "primaryValue": 10.0,
                "customsCode": "C00", "motCode": 0, "partner2Code": 0}
        return {**base, **kw}

    def test_numeric_codes_map_to_iso(self):
        b = self.parse([self.row(), self.row(partnerCode=0), self.row(partnerCode=490),
                        self.row(partnerISO="S19", partnerCode=490), self.row(partnerCode=999)])
        self.assertEqual([t.partner for t in b.trades],
                         [("ISO3166", "IND"), ("MI_AGG", "WLD"), ("ISO3166", "TWN"), ("ISO3166", "TWN")])
        self.assertEqual({t.reporter for t in b.trades}, {("ISO3166", "VNM")})
        self.assertEqual([x["reason"] for x in b.skipped], ["missing_iso"])

    def test_iso_field_wins(self):
        b = self.parse([self.row(reporterISO="VNM", partnerISO="USA", partnerCode=842)])
        self.assertEqual(b.trades[0].partner, ("ISO3166", "USA"))


class ComtradeRequestTest(unittest.TestCase):
    def test_both_flows_use_the_same_request(self):

        class Ctx:
            secret = None
            config = {"reporterCode": "704", "partnerCode": "0,842", "flowCode": ["X", "M"], "cmdCode": ["TOTAL", "27", "8542"],
                      "start_year": 2024}

        class Http:
            urls = []

            def get(self, url, headers):
                self.urls.append(url)
                return Response(url, 200, b'{"data": []}', {})
        records = list(ComtradeConnector().fetch(Ctx, Http()))
        half = len(records) // 2
        self.assertEqual([r.meta["flow"] for r in records], ["X"] * half + ["M"] * half)
        self.assertEqual([u.replace("flowCode=X", "flowCode=M") for u in Http.urls[:half]], Http.urls[half:])
        self.assertIn("cmdCode=TOTAL,27,8542", Http.urls[0])


if __name__ == "__main__":
    unittest.main()
