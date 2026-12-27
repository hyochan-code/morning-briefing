"""Concurrent RSS/Atom news collector with strict recency filtering and history deduplication."""

import calendar
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import re
from typing import Dict, List, Optional, Set, Tuple
import xml.etree.ElementTree as ET

import feedparser
import requests

from feeds import FEEDS, FeedSource
from history import normalize_title_key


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
    body_excerpt: str = ""
    body_verified: bool = False
    corroboration_count: int = 1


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
                return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
            except (OverflowError, ValueError, TypeError):
                pass
    for attr in ("published", "updated"):
        raw = entry.get(attr)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
    return None


def _fetch_single_feed(
    feed: FeedSource, cutoff: datetime, now_utc: datetime
) -> Tuple[FeedSource, List[Article], Optional[str], int]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    }
    try:
        resp = requests.get(feed.url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
        resp.raise_for_status()
    except Exception as exc:
        return feed, [], str(exc), 0

    parsed = feedparser.parse(resp.content)
    articles: List[Article] = []
    dropped_old_or_undated = 0

    for entry in parsed.entries[: feed.max_items * 3]:
        title = _clean_text(entry.get("title", ""), max_len=180)
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue

        published_at = _parse_entry_time(entry)
        # Strictly reject undated articles or anything older than the freshness window
        if published_at is None or published_at < cutoff:
            dropped_old_or_undated += 1
            continue
        # Reject obviously bogus far-future timestamps (> 6h ahead)
        if published_at > now_utc + timedelta(hours=6):
            dropped_old_or_undated += 1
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
            return feed, [], f"XML parse warning: {parse_err}", dropped_old_or_undated

    return feed, articles, None, dropped_old_or_undated


def collect_articles(
    hours: int = 24,
    feeds: Optional[List[FeedSource]] = None,
    exclude_urls: Optional[Set[str]] = None,
    exclude_title_keys: Optional[Set[str]] = None,
) -> Tuple[Dict[str, List[Article]], List[str], Dict[str, int]]:
    """Fetch all feeds concurrently with strict freshness cutoff and multi-day deduplication."""
    active_feeds = feeds or FEEDS
    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(hours=hours)

    grouped: Dict[str, List[Article]] = {
        "macro": [],
        "bigtech_calendar": [],
        "regulation_rwa": [],
        "tech_dev": [],
        "buzz": [],
    }
    errors: List[str] = []
    seen_links: Set[str] = set(exclude_urls or set())
    seen_titles: Set[str] = set(exclude_title_keys or set())

    dropped_old_total = 0
    dropped_history_or_dup = 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_fetch_single_feed, feed, cutoff, now_utc) for feed in active_feeds]
        for fut in as_completed(futures):
            feed, items, err, dropped_old = fut.result()
            dropped_old_total += dropped_old
            if err:
                errors.append(f"[{feed.name}] {err}")
                continue
            for item in items:
                title_key = normalize_title_key(item.title)
                if item.link in seen_links or (title_key and title_key in seen_titles):
                    dropped_history_or_dup += 1
                    continue
                seen_links.add(item.link)
                if title_key:
                    seen_titles.add(title_key)
                grouped.setdefault(item.category, []).append(item)

    epoch_min = datetime(1970, 1, 1, tzinfo=timezone.utc)
    for cat in grouped:
        grouped[cat].sort(key=lambda a: a.published_at or epoch_min, reverse=True)

    stats = {
        "dropped_old_or_undated": dropped_old_total,
        "dropped_history_or_dup": dropped_history_or_dup,
    }
    return grouped, errors, stats
