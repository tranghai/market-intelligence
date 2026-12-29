"""The data sources, by the names the catalog gives them.

catalog.connector_configs.connector_class and registry/*.yaml hold these names. They are labels, not import paths:
they stay as they were when the code moved, so the catalog needs no migration."""
from __future__ import annotations

from mi.data_pipeline.application.ports.sources import SourceConnector
from mi.data_pipeline.infrastructure.sources.comtrade import ComtradeConnector
from mi.data_pipeline.infrastructure.sources.customs import CustomsPdfConnector
from mi.data_pipeline.infrastructure.sources.documents import LocalDocumentConnector
from mi.data_pipeline.infrastructure.sources.figures import ReviewedFiguresConnector
from mi.data_pipeline.infrastructure.sources.nso import MonthlyReportConnector
from mi.data_pipeline.infrastructure.sources.rss import FeedConnector
from mi.data_pipeline.infrastructure.sources.worldbank import IndicatorConnector

CONNECTORS: dict[str, type[SourceConnector]] = {
    "mi.connectors.comtrade:PreviewConnector": ComtradeConnector,
    "mi.connectors.customs:CustomsPdfConnector": CustomsPdfConnector,
    "mi.connectors.customs:CustomsWorkbookConnector": CustomsPdfConnector,     # before the tables were seen to be PDF
    "mi.connectors.documents:LocalDocumentConnector": LocalDocumentConnector,
    "mi.connectors.figures:ReviewedFiguresConnector": ReviewedFiguresConnector,
    "mi.connectors.nso:MonthlyReportConnector": MonthlyReportConnector,
    "mi.connectors.rss:FeedConnector": FeedConnector,
    "mi.connectors.worldbank:IndicatorConnector": IndicatorConnector,
}


def connector_for(name: str) -> SourceConnector:
    if name not in CONNECTORS:
        raise ValueError(f"no connector named {name}; add it to mi.data_pipeline.infrastructure.sources.CONNECTORS")
    return CONNECTORS[name]()
