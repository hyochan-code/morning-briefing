"""Load previously published briefing URLs and headlines to prevent multi-day repeats."""

from datetime import datetime, timedelta
import html
from pathlib import Path
import re
from typing import Dict, List, Set


HREF_RE = re.compile(r'class="source-link"\s+href="([^"]+)"')
HEADLINE_RE = re.compile(r'<h[34]\s+class="(?:story|bc)-headline">(.*?)</h[34]>', re.S)
TAG_RE = re.compile(r"<[^>]+>")


def normalize_title_key(title: str) -> str:
    cleaned = re.sub(r"[^0-9a-zA-Z가-힣]+", "", (title or "").lower())
    return cleaned[:48]


def load_recent_history(
    docs_dir: Path, today_kst: datetime, lookback_days: int = 3
) -> Dict[str, object]:
    """Return URLs, normalized title keys, and raw headlines from the last N days (excluding today)."""
    briefings_dir = docs_dir / "briefings"
    seen_urls: Set[str] = set()
    seen_title_keys: Set[str] = set()
    recent_headlines: List[str] = []

    if not briefings_dir.exists():
        return {
            "urls": seen_urls,
            "title_keys": seen_title_keys,
            "headlines": recent_headlines,
        }

    for delta in range(1, lookback_days + 1):
        day = today_kst - timedelta(days=delta)
        fname = f"briefing-{day.strftime('%Y%m%d')}.html"
        fpath = briefings_dir / fname
        if not fpath.exists():
            continue
        text = fpath.read_text(encoding="utf-8", errors="ignore")
        day_label = day.strftime("%m/%d")

        for u in HREF_RE.findall(text):
            seen_urls.add(html.unescape(u).strip())

        for raw_h in HEADLINE_RE.findall(text):
            clean_h = html.unescape(TAG_RE.sub("", raw_h)).strip()
            if not clean_h:
                continue
            key = normalize_title_key(clean_h)
            if key:
                seen_title_keys.add(key)
            recent_headlines.append(f"[{day_label}] {clean_h}")

    return {
        "urls": seen_urls,
        "title_keys": seen_title_keys,
        "headlines": recent_headlines,
    }
