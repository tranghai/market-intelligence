"""Trade news from RSS or Atom feeds, excerpts only.

TRADE_NEWS keeps headline, link, date and an excerpt of up to excerpt_max_chars (300): news
articles are copyrighted, so the article page itself is never fetched and the feed file is not
kept (may_store_raw is false for this dataset). Feeds are added to the connector config one by
one after their site's terms are read, together with the site's domain in allow_domains.

config: feeds (list of feed URLs), keep_days (items older than this are left out, default 365).
Each item becomes one document (doc_type news, canonical_url = the article link) with one chunk.
"""
from __future__ import annotations

import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree as ET

from mi.data_pipeline.application.ports.sources import HttpClient
from mi.data_pipeline.domain.ingestion import FetchContext, ParsedBatch, RawRecord, Release
from mi.shared.domain.documents import ChunkPiece, DocumentItem, injection_risk, sha256_of

ATOM = "{http://www.w3.org/2005/Atom}"


def _text(s: str | None) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def parse_feed(payload: bytes) -> list[dict[str, Any]]:
    """[{title, link, published, summary}] from RSS 2.0 or Atom. External entities are not resolved."""
    if b"<!ENTITY" in payload[:4096]:
        raise ValueError("feed declares XML entities; refused")
    root = ET.fromstring(payload)
    items = []
    for it in root.iter("item"):
        items.append({"title": _text(it.findtext("title")), "link": (it.findtext("link") or "").strip(),
                      "published": _date(it.findtext("pubDate")), "summary": _text(it.findtext("description"))})
    for it in root.iter(f"{ATOM}entry"):
        links = it.findall(f"{ATOM}link")
        link = next((a.get("href") for a in links if a.get("rel") in (None, "alternate")), "")
        items.append({"title": _text(it.findtext(f"{ATOM}title")), "link": (link or "").strip(),
                      "published": _date(it.findtext(f"{ATOM}published") or it.findtext(f"{ATOM}updated")),
                      "summary": _text(it.findtext(f"{ATOM}summary") or it.findtext(f"{ATOM}content"))})
    return [i for i in items if i["link"].startswith(("https://", "http://")) and i["title"]]


def item_document(item: dict[str, Any], excerpt_chars: int, publisher: str | None) -> DocumentItem:
    text = f"{item['title']}. {item['summary']}".strip()[:excerpt_chars]
    return DocumentItem(
        canonical_url=item["link"], title=item["title"][:300], doc_type="news", publisher=publisher,
        published_at=item["published"], sector_codes=["EXPORT"],
        chunks=[ChunkPiece(text, None, None, [], 0, len(text))],
        text_sha256=sha256_of(text), parser="rss",
        injection_risk=injection_risk(text),
    )


class FeedConnector:
    def fetch(self, ctx: FetchContext, http: HttpClient) -> Iterator[RawRecord]:
        excerpt = min(int(ctx.config.get("excerpt_chars", 300)), ctx.rights.excerpt_max_chars)
        for feed in ctx.config.get("feeds") or []:
            resp = http.get(feed)
            yield RawRecord(source_url=feed, fetched_at=datetime.now(UTC), content_type="application/xml",
                            payload=resp.body, file_name="feed.xml", http_status=resp.status,
                            release=Release(None, None),
                            meta={"excerpt_chars": excerpt, "keep_days": int(ctx.config.get("keep_days", 365)),
                                  "publisher": feed.split("/")[2]})

    def parse(self, record: RawRecord) -> ParsedBatch:
        try:
            items = parse_feed(record.payload)
        except (ET.ParseError, ValueError) as exc:
            return ParsedBatch(skipped=[{"reason": "feed_not_read", "feed": record.source_url,
                                         "error": str(exc)[:200]}])
        cutoff = record.fetched_at - timedelta(days=record.meta["keep_days"])
        docs = [item_document(i, record.meta["excerpt_chars"], record.meta["publisher"])
                for i in items if not i["published"] or i["published"] >= cutoff]
        return ParsedBatch(documents=docs)

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        return dict(ctx.cursor or {})
