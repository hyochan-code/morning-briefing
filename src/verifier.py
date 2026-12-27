"""Article content & date verification + cross-source corroboration.

For candidate articles:
1. Measures cross-outlet corroboration (how many distinct sources report the same event).
2. Fetches actual article pages concurrently (for non-redirect direct URLs) to:
   - Re-verify the real publication timestamp (meta article:published_time / JSON-LD datePublished),
     rejecting stale articles older than `max_age_hours` that RSS feeds re-surfaced.
   - Extract verified body paragraphs (up to ~750 chars) so the LLM summarizes real article
     facts instead of speculating from headlines.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import html
import json
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

import requests


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
FETCH_TIMEOUT = 8
MAX_BODY_CHARS = 750

SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", re.S | re.I)
P_TAG_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
META_DATE_PATTERNS = [
    re.compile(r'<meta[^>]+(?:property|name)=["\'](?:article:published_time|og:published_time|pubdate|date|DC\.date\.issued)["\'][^>]+content=["\']([^"\']+)["\']', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:article:published_time|og:published_time|pubdate|date|DC\.date\.issued)["\']', re.I),
]
JSONLD_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
TOKEN_RE = re.compile(r"[a-zA-Z0-9가-힣]{2,}")
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "will", "have", "are", "was",
    "were", "has", "had", "not", "but", "into", "over", "after", "about", "says", "said",
    "news", "today", "market", "stocks", "crypto", "price", "update", "report", "more",
    "2026", "2027", "amid", "says", "could", "would", "what", "how", "why", "who",
    "한다", "했다", "있는", "없는", "대한", "위해", "통해", "관련", "시장", "전망", "발표",
}


def _tokenize_title(title: str) -> Set[str]:
    tokens = {t.lower() for t in TOKEN_RE.findall(title or "")}
    return {t for t in tokens if t not in STOPWORDS and len(t) >= 2}


def _parse_iso_datetime(raw: str) -> Optional[datetime]:
    val = (raw or "").strip()
    if not val:
        return None
    # Normalize trailing Z and common variants
    val = val.replace("Z", "+00:00")
    # Trim sub-second noise if malformed
    try:
        dt = datetime.fromisoformat(val[:32])
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    m = re.match(r"(\d{4}-\d{2}-\d{2})", val)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _extract_page_published_at(page_html: str) -> Optional[datetime]:
    for pat in META_DATE_PATTERNS:
        m = pat.search(page_html)
        if m:
            dt = _parse_iso_datetime(m.group(1))
            if dt:
                return dt

    for raw_ld in JSONLD_RE.findall(page_html)[:5]:
        try:
            obj = json.loads(raw_ld.strip())
        except Exception:
            continue
        objs = obj if isinstance(obj, list) else [obj]
        for item in objs:
            if not isinstance(item, dict):
                continue
            for key in ("datePublished", "dateCreated"):
                if isinstance(item.get(key), str):
                    dt = _parse_iso_datetime(item[key])
                    if dt:
                        return dt
    return None


def _extract_body_excerpt(page_html: str) -> str:
    cleaned = SCRIPT_STYLE_RE.sub(" ", page_html)
    paragraphs: List[str] = []
    for raw_p in P_TAG_RE.findall(cleaned):
        text = html.unescape(TAG_RE.sub(" ", raw_p))
        text = WS_RE.sub(" ", text).strip()
        if len(text) < 45:
            continue
        low = text.lower()
        if any(skip in low for skip in ("cookie", "subscribe", "sign up", "all rights reserved", "javascript", "privacy policy")):
            continue
        paragraphs.append(text)
        if sum(len(p) for p in paragraphs) >= MAX_BODY_CHARS:
            break

    joined = " ".join(paragraphs).strip()
    if len(joined) > MAX_BODY_CHARS:
        joined = joined[: MAX_BODY_CHARS - 1].rstrip() + "…"
    return joined


def _is_direct_fetchable(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    # Google News RSS links use encrypted JS redirects that don't serve article HTML directly
    if not host or "news.google.com" in host:
        return False
    return True


def _fetch_and_verify_one(article, max_age_hours: int) -> Tuple[object, bool, Optional[str]]:
    """Fetch direct article HTML to extract verified body and re-check true publish date."""
    if not _is_direct_fetchable(article.link):
        return article, True, None

    try:
        resp = requests.get(
            article.link,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            timeout=FETCH_TIMEOUT,
            allow_redirects=True,
        )
        if not resp.ok or "text/html" not in (resp.headers.get("Content-Type") or "").lower():
            return article, True, None
        page_html = resp.text[:250_000]
    except Exception:
        return article, True, None

    # Re-verify real publish date embedded in the page
    real_dt = _extract_page_published_at(page_html)
    if real_dt:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        if real_dt < cutoff:
            return article, False, f"stale page date ({real_dt.strftime('%Y-%m-%d')})"
        # Prefer verified real publish date if RSS date was missing or inaccurate
        article.published_at = real_dt

    excerpt = _extract_body_excerpt(page_html)
    if len(excerpt) >= 120:
        article.body_excerpt = excerpt
        article.body_verified = True

    return article, True, None


def annotate_corroboration(grouped: Dict[str, List]) -> None:
    """Count how many distinct outlets report overlapping news across all collected articles."""
    all_articles = [a for items in grouped.values() for a in items]
    token_sets = [_tokenize_title(a.title) for a in all_articles]

    for i, art in enumerate(all_articles):
        t_i = token_sets[i]
        if len(t_i) < 3:
            continue
        matched_sources = {art.source.lower()}
        for j, other in enumerate(all_articles):
            if i == j:
                continue
            if other.source.lower() in matched_sources:
                continue
            overlap = t_i & token_sets[j]
            # 3+ meaningful shared keywords (or >= 50% overlap on short titles) signals same event
            if len(overlap) >= 3 or (len(overlap) >= 2 and len(overlap) / min(len(t_i), len(token_sets[j])) >= 0.5):
                matched_sources.add(other.source.lower())
        art.corroboration_count = len(matched_sources)


def verify_articles(
    grouped: Dict[str, List],
    max_age_hours: int = 36,
    max_fetch_per_cat: int = 10,
) -> Tuple[Dict[str, List], Dict[str, int]]:
    """Verify top direct-URL articles' content/dates and annotate cross-source corroboration."""
    annotate_corroboration(grouped)

    # Select top direct-URL candidates per category for body & date verification
    to_fetch = []
    for cat, items in grouped.items():
        count = 0
        for art in items:
            if _is_direct_fetchable(art.link):
                to_fetch.append((cat, art))
                count += 1
                if count >= max_fetch_per_cat:
                    break

    stale_ids = set()
    verified_body_count = 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {
            pool.submit(_fetch_and_verify_one, art, max_age_hours): (cat, art)
            for cat, art in to_fetch
        }
        for fut in as_completed(futs):
            art, keep, reason = fut.result()
            if not keep:
                stale_ids.add(id(art))
                print(f"  ! [verifier] Dropped stale article: {art.title[:60]} ({reason})")
            elif art.body_verified:
                verified_body_count += 1

    # Remove stale articles & sort verified/corroborated newest articles first
    epoch_min = datetime(1970, 1, 1, tzinfo=timezone.utc)
    corroborated_count = 0
    for cat in list(grouped.keys()):
        kept = [a for a in grouped[cat] if id(a) not in stale_ids]
        for a in kept:
            if a.corroboration_count >= 2:
                corroborated_count += 1
        kept.sort(
            key=lambda a: (
                1 if (a.body_verified or a.corroboration_count >= 2) else 0,
                a.published_at or epoch_min,
            ),
            reverse=True,
        )
        grouped[cat] = kept

    stats = {
        "body_verified": verified_body_count,
        "corroborated": corroborated_count,
        "stale_dropped": len(stale_ids),
    }
    return grouped, stats
