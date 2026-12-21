"""Trade news from RSS or Atom feeds, excerpts only. Draft by Claude, 2026-12-21.

TRADE_NEWS keeps headline, link, date and an excerpt of up to excerpt_max_chars (300): news
articles are copyrighted, so the article page itself is never fetched and the feed file is not
kept (may_store_raw is false for this dataset). Feeds are added to the connector config one by
one after their site's terms are read, together with the site's domain in allow_domains.

config: feeds (list of feed URLs), keep_days (items older than this are left out, default 365).
Each item becomes one document (doc_type news, canonical_url = the article link) with one chunk.
"""
from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterator
from xml.etree import ElementTree as ET

from mi.connectors.contract import ChunkPiece, DocumentItem, FetchContext, ParsedBatch, RawRecord, Release
from mi.docs.extract import injection_risk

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
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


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
        link = next((l.get("href") for l in it.findall(f"{ATOM}link") if l.get("rel") in (None, "alternate")), "")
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
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(), parser="rss",
        injection_risk=injection_risk(text),
    )


class FeedConnector:
    source_code = "VN_TRADE_PRESS"

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        return [{"feed": f} for f in ctx.config.get("feeds") or []]

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        excerpt = min(int(ctx.config.get("excerpt_chars", 300)), ctx.rights.excerpt_max_chars)
        for feed in ctx.config.get("feeds") or []:
            resp = http.get(feed)
            yield RawRecord(source_url=feed, fetched_at=datetime.now(timezone.utc), content_type="application/xml",
                            payload=resp.body, file_name="feed.xml", http_status=resp.status,
                            release=Release(None, None),
                            meta={"excerpt_chars": excerpt, "keep_days": int(ctx.config.get("keep_days", 365)),
                                  "publisher": feed.split("/")[2]})

    def parse(self, record: RawRecord) -> ParsedBatch:
        try:
            items = parse_feed(record.payload)
        except (ET.ParseError, ValueError) as exc:
            return ParsedBatch(skipped=[{"reason": "feed_not_read", "feed": record.source_url, "error": str(exc)[:200]}])
        cutoff = record.fetched_at - timedelta(days=record.meta["keep_days"])
        docs = [item_document(i, record.meta["excerpt_chars"], record.meta["publisher"])
                for i in items if not i["published"] or i["published"] >= cutoff]
        return ParsedBatch(documents=docs)

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        return dict(ctx.cursor or {})
