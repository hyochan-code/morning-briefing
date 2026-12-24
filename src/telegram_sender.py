"""Concise Telegram notifier: sends '오늘의 한 줄', key headlines, and the web briefing link."""

from datetime import datetime, timedelta, timezone
import html
import os
from typing import Any, Dict, List, Optional


KST = timezone(timedelta(hours=9))
WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]
TELEGRAM_MAX_CHARS = 3900


def _esc(text: str) -> str:
    return html.escape((text or "").strip(), quote=True)


def render_telegram_digest(
    briefing: Dict[str, Any],
    now_kst: datetime,
    briefing_url: Optional[str] = None,
) -> List[str]:
    """Render a short morning Telegram push matching the editorial style.

    Includes:
    - Date header & '오늘의 한 줄'
    - 거시경제 Top 5 headlines
    - 블록체인 핵심 headlines
    - Direct link to the full newspaper-style HTML briefing page (GitHub Pages)
    """
    weekday = WEEKDAYS_KO[now_kst.weekday()]
    date_label = now_kst.strftime(f"%m.%d ({weekday})")

    lines = [
        f"☀️ <b>모닝 브리핑 {date_label}</b>",
        "",
        f"💡 <b>오늘의 한 줄</b>",
        f"{_esc(briefing.get('one_line_takeaway'))}",
        "",
        "🌍 <b>거시경제 Top 5</b>",
    ]

    for idx, item in enumerate(briefing.get("macro_top5") or [], 1):
        lines.append(f"{idx}. {_esc(item.get('headline'))}")

    bc = briefing.get("blockchain") or {}
    bc_headlines: List[str] = []
    for sub, prefix in (
        ("regulation_rwa", "제도·규제"),
        ("tech_dev", "기술·보안"),
        ("buzz", "화제"),
    ):
        for item in bc.get(sub) or []:
            h = (item.get("headline") or "").strip()
            if h:
                if h.startswith("["):
                    bc_headlines.append(_esc(h))
                else:
                    bc_headlines.append(f"[{prefix}] {_esc(h)}")

    if bc_headlines:
        lines.append("")
        lines.append("⛓️ <b>블록체인 핵심 이슈</b>")
        for h in bc_headlines[:6]:
            lines.append(f"• {h}")

    if briefing_url:
        safe_url = html.escape(briefing_url.strip(), quote=True)
        lines.append("")
        lines.append(f'📰 <a href="{safe_url}">오늘의 전체 브리핑 웹페이지 열기 ↗</a>')

    text = "\n".join(lines).strip()
    if len(text) <= TELEGRAM_MAX_CHARS:
        return [text]

    # Split safely if unusually long
    chunks: List[str] = []
    buf = ""
    for line in lines:
        candidate = f"{buf}\n{line}" if buf else line
        if len(candidate) <= TELEGRAM_MAX_CHARS:
            buf = candidate
        else:
            chunks.append(buf)
            buf = line
    if buf:
        chunks.append(buf)
    return chunks


def send_telegram_messages(messages: List[str]) -> None:
    """Send HTML messages via Telegram Bot API with plain-text fallback."""
    import requests

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN 또는 TELEGRAM_CHAT_ID 환경 변수가 설정되지 않았습니다."
        )

    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    for idx, text in enumerate(messages, 1):
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
        resp = requests.post(endpoint, json=payload, timeout=15)
        if not resp.ok:
            print(f"[telegram] HTML send failed ({resp.status_code}): {resp.text}")
            fallback = {
                "chat_id": chat_id,
                "text": text,
                "disable_web_page_preview": False,
            }
            resp2 = requests.post(endpoint, json=fallback, timeout=15)
            resp2.raise_for_status()
        print(f"[telegram] Sent chunk {idx}/{len(messages)} ({len(text)} chars)")
