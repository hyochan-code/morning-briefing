"""Concurrent RSS/Atom news collector with recency filtering and deduplication."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import re
import time
from typing import Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

import feedparser
import requests

from feeds import FEEDS, FeedSource


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 MorningBriefingBot/1.0"
)
REQUEST_TIMEOUT_SECONDS = 15
HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")


@dataclass
class Article:
    category: str
    source: str
    lang: str
    title: str
    link: str
    summary: str
    published_at: Optional[datetime]


def _clean_text(raw: str, max_len: int = 260) -> str:
    text = html.unescape(raw or "")
    text = HTML_TAG_RE.sub(" ", text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def _parse_entry_time(entry) -> Optional[datetime]:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = entry.get(attr)
        if parsed:
            try:
                return datetime.fromtimestamp(time.mktime(parsed), tz=timezone.utc)
            except (OverflowError, ValueError, TypeError):
                pass
    for attr in ("published", "updated"):
        raw = entry.get(attr)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
    return None


def _normalize_title_key(title: str) -> str:
    cleaned = re.sub(r"[^0-9a-zA-Z가-힣]+", "", title.lower())
    return cleaned[:48]


def _fetch_single_feed(
    feed: FeedSource, cutoff: datetime
) -> Tuple[FeedSource, List[Article], Optional[str]]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    }
    try:
        resp = requests.get(feed.url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
        resp.raise_for_status()
    except Exception as exc:
        return feed, [], str(exc)

    parsed = feedparser.parse(resp.content)
    articles: List[Article] = []
    for entry in parsed.entries[: feed.max_items * 2]:
        title = _clean_text(entry.get("title", ""), max_len=180)
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue

        published_at = _parse_entry_time(entry)
        if published_at and published_at < cutoff:
            continue

        summary = _clean_text(
            entry.get("summary") or entry.get("description") or "", max_len=260
        )
        source_name = feed.name
        if isinstance(entry.get("source"), dict) and entry["source"].get("title"):
            source_name = f"{entry['source']['title']}"

        articles.append(
            Article(
                category=feed.category,
                source=source_name,
                lang=feed.lang,
                title=title,
                link=link,
                summary=summary,
                published_at=published_at,
            )
        )
        if len(articles) >= feed.max_items:
            break

    if not articles and parsed.bozo:
        try:
            ET.fromstring(resp.content)
        except ET.ParseError as parse_err:
            return feed, [], f"XML parse warning: {parse_err}"

    return feed, articles, None


def collect_articles(
    hours: int = 36, feeds: Optional[List[FeedSource]] = None
) -> Tuple[Dict[str, List[Article]], List[str]]:
    """Fetch all configured feeds concurrently, deduplicate, and group by category."""
    active_feeds = feeds or FEEDS
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

    grouped: Dict[str, List[Article]] = {
        "macro": [],
        "bigtech_calendar": [],
        "regulation_rwa": [],
        "tech_dev": [],
        "buzz": [],
    }
    errors: List[str] = []
    seen_links = set()
    seen_titles = set()

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_fetch_single_feed, feed, cutoff) for feed in active_feeds]
        for fut in as_completed(futures):
            feed, items, err = fut.result()
            if err:
                errors.append(f"[{feed.name}] {err}")
                continue
            for item in items:
                title_key = _normalize_title_key(item.title)
                if item.link in seen_links or (title_key and title_key in seen_titles):
                    continue
                seen_links.add(item.link)
                if title_key:
                    seen_titles.add(title_key)
                grouped.setdefault(item.category, []).append(item)

    epoch_min = datetime(1970, 1, 1, tzinfo=timezone.utc)
    for cat in grouped:
        grouped[cat].sort(key=lambda a: a.published_at or epoch_min, reverse=True)

    return grouped, errors
