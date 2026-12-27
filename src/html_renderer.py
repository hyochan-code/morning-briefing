"""Newspaper-style single-file HTML renderer (mobile-first, Korean up=red/down=blue, dark mode)."""

from datetime import datetime, timedelta, timezone
import html
from pathlib import Path
from typing import Any, Dict, List, Tuple


KST = timezone(timedelta(hours=9))
WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]


def _esc(val: Any) -> str:
    return html.escape(str(val or "").strip(), quote=True)


def _safe_url(url: str) -> str:
    cleaned = (url or "").strip()
    if cleaned.startswith(("http://", "https://")):
        return html.escape(cleaned, quote=True)
    return ""


def _dir_class(direction: str) -> str:
    if direction == "up":
        return "dir-up"
    if direction == "down":
        return "dir-down"
    return "dir-flat"


def _collect_sources(briefing: Dict[str, Any]) -> List[Tuple[str, str]]:
    seen = set()
    sources: List[Tuple[str, str]] = []

    def _add(src: str, url: str) -> None:
        u = _safe_url(url)
        s = (src or "").strip() or "원문"
        key = (s, u)
        if u and key not in seen:
            seen.add(key)
            sources.append((s, u))

    for item in briefing.get("macro_top5") or []:
        _add(item.get("source", ""), item.get("url", ""))
    for item in briefing.get("bigtech_movers") or []:
        _add(item.get("source", ""), item.get("url", ""))
    bc = briefing.get("blockchain") or {}
    for sub in ("regulation_rwa", "tech_dev", "buzz"):
        for item in bc.get(sub) or []:
            _add(item.get("source", ""), item.get("url", ""))
    return sources


def _render_indices_html(indices: List[Dict[str, Any]]) -> str:
    cards: List[str] = []
    for q in indices:
        cls = _dir_class(q.get("direction", "na"))
        cards.append(
            f"""
            <div class="index-card">
              <div class="index-label">{_esc(q.get("label"))}</div>
              <div class="index-price">{_esc(q.get("price_display"))}</div>
              <div class="index-change {cls}">{_esc(q.get("change_display"))}</div>
            </div>
            """
        )
    return "\n".join(cards)


def _render_macro_table_html(rows: List[Dict[str, Any]]) -> str:
    trs: List[str] = []
    for q in rows:
        cls = _dir_class(q.get("direction", "na"))
        trs.append(
            f"""
            <tr>
              <td class="col-label">{_esc(q.get("label"))}</td>
              <td class="col-num">{_esc(q.get("price_display"))}</td>
              <td class="col-num {cls}">{_esc(q.get("change_display"))}</td>
            </tr>
            """
        )
    return "\n".join(trs)


def _render_verification_meta(item: Dict[str, Any]) -> str:
    parts: List[str] = []
    v = (item.get("verification") or "").strip()
    if v:
        if "본문" in v or "교차" in v:
            parts.append(f'<span class="badge badge-verified">✓ {_esc(v)}</span>')
        else:
            parts.append(f'<span class="badge badge-soft">{_esc(v)}</span>')
    pub = (item.get("published_kst") or "").strip()
    if pub:
        parts.append(f'<span class="pub-time">{_esc(pub)} KST</span>')
    return "".join(parts)


def _render_macro_top5_html(items: List[Dict[str, Any]]) -> str:
    blocks: List[str] = []
    for idx, item in enumerate(items, 1):
        region = _esc(item.get("region") or "글로벌")
        meta_extra = _render_verification_meta(item)
        url = _safe_url(item.get("url") or "")
        source = _esc(item.get("source") or "원문")
        link_html = (
            f'<a class="source-link" href="{url}" target="_blank" rel="noopener noreferrer">{source} 원문 보기 ↗</a>'
            if url
            else f'<span class="source-link">{source}</span>'
        )
        blocks.append(
            f"""
            <article class="story-card">
              <div class="story-meta">
                <span class="story-num">0{idx}</span>
                <span class="badge">{region}</span>
                {meta_extra}
              </div>
              <h3 class="story-headline">{_esc(item.get("headline"))}</h3>
              <p class="story-summary">{_esc(item.get("summary"))}</p>
              <div class="insight-box">
                <div class="insight-title">왜 중요한가</div>
                <p>{_esc(item.get("why_it_matters"))}</p>
              </div>
              <div class="checkpoint-box">
                <span class="checkpoint-label">체크 포인트</span>
                <span>{_esc(item.get("check_point"))}</span>
              </div>
              <div class="story-footer">{link_html}</div>
            </article>
            """
        )
    if not blocks:
        return '<p class="empty-note">최근 24시간 내 선별된 거시경제 신규 헤드라인이 없습니다.</p>'
    return "\n".join(blocks)


def _render_bigtech_html(
    movers: List[Dict[str, Any]], quotes: List[Dict[str, Any]]
) -> str:
    quote_map = {q.get("symbol"): q for q in quotes}
    cards: List[str] = []
    for m in movers:
        sym = (m.get("symbol") or "").upper()
        q = quote_map.get(sym, {})
        price_str = _esc(q.get("price_display") or "확인 불가")
        chg_str = _esc(q.get("change_display") or "확인 불가")
        cls = _dir_class(q.get("direction", "na"))
        url = _safe_url(m.get("url") or "")
        source = _esc(m.get("source") or "원문")
        link_html = (
            f'<a class="source-link" href="{url}" target="_blank" rel="noopener noreferrer">{source} ↗</a>'
            if url
            else ""
        )
        cards.append(
            f"""
            <div class="mover-card">
              <div class="mover-head">
                <div>
                  <span class="mover-name">{_esc(m.get("name") or sym)}</span>
                  <span class="mover-sym">{_esc(sym)}</span>
                </div>
                <div class="mover-quote">
                  <span class="mover-price">{price_str}</span>
                  <span class="mover-chg {cls}">{chg_str}</span>
                </div>
              </div>
              <p class="mover-reason">{_esc(m.get("reason"))}</p>
              <div class="story-footer">{link_html}</div>
            </div>
            """
        )
    if not cards:
        return '<p class="empty-note">직전 장에서 특이 뉴스가 확인된 주요 빅테크 종목이 없었습니다.</p>'
    return "\n".join(cards)


def _render_blockchain_items_html(items: List[Dict[str, Any]], detailed: bool = True) -> str:
    blocks: List[str] = []
    for item in items:
        tag = _esc(item.get("tag") or "")
        tag_html = f'<span class="badge badge-bc">{tag}</span>' if tag else ""
        meta_extra = _render_verification_meta(item)
        meta_row = (
            f'<div class="story-meta">{tag_html}{meta_extra}</div>'
            if (tag_html or meta_extra)
            else ""
        )
        url = _safe_url(item.get("url") or "")
        source = _esc(item.get("source") or "원문")
        link_html = (
            f'<a class="source-link" href="{url}" target="_blank" rel="noopener noreferrer">{source} 원문 보기 ↗</a>'
            if url
            else f'<span class="source-link">{source}</span>'
        )
        why_html = ""
        if detailed and item.get("why_it_matters"):
            why_html = (
                f'<div class="insight-box">'
                f'<div class="insight-title">핵심 의미</div>'
                f'<p>{_esc(item.get("why_it_matters"))}</p>'
                f"</div>"
            )
        cp_html = ""
        if detailed and item.get("check_point"):
            cp_html = (
                f'<div class="checkpoint-box">'
                f'<span class="checkpoint-label">체크 포인트</span>'
                f'<span>{_esc(item.get("check_point"))}</span>'
                f"</div>"
            )
        term_html = ""
        if item.get("term_note"):
            term_html = (
                f'<div class="term-box">'
                f'<span class="term-label">용어 풀이</span>'
                f'<span>{_esc(item.get("term_note"))}</span>'
                f"</div>"
            )
        blocks.append(
            f"""
            <article class="bc-card">
              {meta_row}
              <h4 class="bc-headline">{_esc(item.get("headline"))}</h4>
              <p class="story-summary">{_esc(item.get("summary"))}</p>
              {why_html}
              {cp_html}
              {term_html}
              <div class="story-footer">{link_html}</div>
            </article>
            """
        )
    if not blocks:
        return '<p class="empty-note">최근 24시간 내 해당 분야에서 검증된 신규 기사가 적었습니다.</p>'
    return "\n".join(blocks)


def _render_schedule_html(events: List[Dict[str, Any]]) -> str:
    if not events:
        return '<p class="empty-note">오늘 확인된 주요 경제지표 발표·실적 일정이 없습니다.</p>'
    rows: List[str] = []
    for ev in events:
        rows.append(
            f"""
            <li class="schedule-item">
              <div class="schedule-time">{_esc(ev.get("time_or_window") or "오늘 예정")}</div>
              <div class="schedule-body">
                <strong>{_esc(ev.get("event"))}</strong>
                <p>{_esc(ev.get("note"))}</p>
              </div>
            </li>
            """
        )
    return f'<ul class="schedule-list">{"".join(rows)}</ul>'


def render_briefing_html(
    market: Dict[str, Any],
    briefing: Dict[str, Any],
    now_kst: datetime,
    archive_links: List[Tuple[str, str]],
) -> str:
    """Build a complete, standalone newspaper-style HTML document."""
    weekday = WEEKDAYS_KO[now_kst.weekday()]
    date_title = now_kst.strftime("%m.%d")
    date_full = now_kst.strftime(f"%Y년 %m월 %d일 ({weekday}) %H:%M KST")

    fallback_banner = ""
    if not market.get("yahoo_accessible"):
        providers = ", ".join(market.get("providers_used") or [])
        provider_note = f" ({_esc(providers)})" if providers else ""
        fallback_banner = (
            '<div class="notice-banner">'
            f"Yahoo Finance 접속 제한으로 대체 출처{provider_note}를 함께 사용했습니다. 확인되지 않은 수치는 '확인 불가'로 표기했습니다."
            "</div>"
        )

    groups = market.get("groups") or {}
    indices_html = _render_indices_html(groups.get("indices") or [])
    macro_table_html = _render_macro_table_html(groups.get("macro_crypto") or [])
    macro_top5_html = _render_macro_top5_html(briefing.get("macro_top5") or [])
    bigtech_html = _render_bigtech_html(
        briefing.get("bigtech_movers") or [], groups.get("bigtech") or []
    )

    bc = briefing.get("blockchain") or {}
    bc_reg_html = _render_blockchain_items_html(bc.get("regulation_rwa") or [], detailed=True)
    bc_tech_html = _render_blockchain_items_html(bc.get("tech_dev") or [], detailed=True)
    bc_buzz_html = _render_blockchain_items_html(bc.get("buzz") or [], detailed=False)
    schedule_html = _render_schedule_html(briefing.get("today_schedule") or [])

    sources = _collect_sources(briefing)
    sources_html = (
        "".join(
            f'<li><a href="{u}" target="_blank" rel="noopener noreferrer">{_esc(s)}</a></li>'
            for s, u in sources
        )
        or "<li>수집된 원문 링크 없음</li>"
    )

    archive_html = ""
    if archive_links:
        pills = "".join(
            f'<a class="archive-pill" href="{_esc(href)}">{_esc(label)}</a>'
            for label, href in archive_links[:14]
        )
        archive_html = f"""
        <section class="section archive-section">
          <h2 class="section-title">지난 브리핑 아카이브</h2>
          <div class="archive-list">{pills}</div>
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>모닝 브리핑 {date_title}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600;700&family=Noto+Serif+KR:wght@600;700;900&display=swap" rel="stylesheet" />
  <style>
    :root {{
      --bg: #faf9f6;
      --surface: #ffffff;
      --surface-soft: #f3f1ec;
      --text: #1a1a1a;
      --text-muted: #5c5c5c;
      --border: #dfdcd4;
      --border-strong: #1a1a1a;
      --accent: #1f3a5f;
      --accent-soft: #edf2f8;
      --bc-accent: #4c3a8a;
      --bc-soft: #f2effb;
      --term-bg: #f6f4ec;
      --up: #c92a2a;
      --down: #1864ab;
      --flat: #6c757d;
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not([data-theme="light"]) {{
        --bg: #121316;
        --surface: #1b1d22;
        --surface-soft: #23262d;
        --text: #eceef2;
        --text-muted: #a1a8b5;
        --border: #2f333d;
        --border-strong: #d4d8e1;
        --accent: #8ab4f8;
        --accent-soft: #1d2738;
        --bc-accent: #b79eff;
        --bc-soft: #252038;
        --term-bg: #26251f;
        --up: #ff6b6b;
        --down: #74c0fc;
        --flat: #9aa0a6;
      }}
    }}
    :root[data-theme="dark"] {{
      --bg: #121316;
      --surface: #1b1d22;
      --surface-soft: #23262d;
      --text: #eceef2;
      --text-muted: #a1a8b5;
      --border: #2f333d;
      --border-strong: #d4d8e1;
      --accent: #8ab4f8;
      --accent-soft: #1d2738;
      --bc-accent: #b79eff;
      --bc-soft: #252038;
      --term-bg: #26251f;
      --up: #ff6b6b;
      --down: #74c0fc;
      --flat: #9aa0a6;
    }}

    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: "Noto Sans KR", -apple-system, BlinkMacSystemFont, sans-serif;
      line-height: 1.72;
      font-size: 16px;
      -webkit-font-smoothing: antialiased;
    }}
    .container {{
      max-width: 780px;
      margin: 0 auto;
      padding: 28px 20px 64px;
    }}
    .masthead {{
      border-top: 3px solid var(--border-strong);
      border-bottom: 1px solid var(--border-strong);
      padding: 18px 0 16px;
      margin-bottom: 24px;
    }}
    .masthead-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      font-size: 13px;
      color: var(--text-muted);
      margin-bottom: 8px;
    }}
    .edition-tag {{
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--accent);
    }}
    .theme-btn {{
      background: var(--surface);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 12px;
      cursor: pointer;
    }}
    h1.paper-title {{
      font-family: "Noto Serif KR", Georgia, serif;
      font-size: clamp(26px, 5vw, 36px);
      font-weight: 900;
      margin: 0 0 8px;
      letter-spacing: -0.02em;
      line-height: 1.25;
    }}
    .masthead-sub {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px 16px;
      font-size: 13.5px;
      color: var(--text-muted);
    }}
    .notice-banner {{
      background: var(--term-bg);
      border: 1px solid var(--border);
      border-left: 4px solid var(--up);
      padding: 12px 14px;
      border-radius: 6px;
      font-size: 14px;
      margin-bottom: 20px;
    }}
    .takeaway {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 4px solid var(--accent);
      padding: 18px 20px;
      border-radius: 8px;
      margin-bottom: 32px;
    }}
    .takeaway-label {{
      font-size: 12px;
      font-weight: 700;
      color: var(--accent);
      letter-spacing: 0.06em;
      margin-bottom: 6px;
    }}
    .takeaway p {{
      font-family: "Noto Serif KR", Georgia, serif;
      font-size: 18px;
      font-weight: 600;
      margin: 0;
      line-height: 1.55;
    }}
    .section {{
      margin-bottom: 40px;
    }}
    .section-title {{
      font-family: "Noto Serif KR", Georgia, serif;
      font-size: 22px;
      font-weight: 700;
      margin: 0 0 16px;
      padding-bottom: 8px;
      border-bottom: 2px solid var(--border-strong);
      letter-spacing: -0.01em;
    }}
    .subsection-title {{
      font-family: "Noto Serif KR", Georgia, serif;
      font-size: 17px;
      font-weight: 700;
      margin: 24px 0 12px;
      color: var(--bc-accent);
    }}
    .indices-grid {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 12px;
      margin-bottom: 16px;
    }}
    @media (max-width: 600px) {{
      .indices-grid {{ grid-template-columns: 1fr; }}
    }}
    .index-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px 16px;
    }}
    .index-label {{
      font-size: 13px;
      color: var(--text-muted);
      margin-bottom: 4px;
    }}
    .index-price {{
      font-size: 21px;
      font-weight: 700;
      font-variant-numeric: tabular-nums;
    }}
    .index-change {{
      font-size: 14px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      margin-top: 2px;
    }}
    .dir-up {{ color: var(--up); }}
    .dir-down {{ color: var(--down); }}
    .dir-flat {{ color: var(--flat); }}

    .market-table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: hidden;
      margin-bottom: 16px;
      font-size: 14.5px;
    }}
    .market-table th, .market-table td {{
      padding: 10px 14px;
      border-bottom: 1px solid var(--border);
    }}
    .market-table th {{
      background: var(--surface-soft);
      text-align: left;
      font-size: 13px;
      color: var(--text-muted);
      font-weight: 600;
    }}
    .market-table tr:last-child td {{ border-bottom: none; }}
    .col-num {{
      text-align: right;
      font-variant-numeric: tabular-nums;
      font-weight: 600;
    }}
    .market-commentary {{
      background: var(--surface-soft);
      padding: 14px 16px;
      border-radius: 8px;
      margin: 0;
      font-size: 15px;
    }}

    .story-card, .bc-card, .mover-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px;
      margin-bottom: 16px;
    }}
    .story-meta {{
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px 8px;
      margin-bottom: 8px;
    }}
    .story-num {{
      font-family: "Noto Serif KR", Georgia, serif;
      font-size: 18px;
      font-weight: 900;
      color: var(--accent);
    }}
    .badge {{
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
    }}
    .badge-bc {{
      background: var(--bc-soft);
      color: var(--bc-accent);
    }}
    .badge-verified {{
      background: #e6f4ea;
      color: #137333;
    }}
    .badge-soft {{
      background: var(--surface-soft);
      color: var(--text-muted);
    }}
    .pub-time {{
      font-size: 12px;
      color: var(--text-muted);
      margin-left: auto;
      font-variant-numeric: tabular-nums;
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not([data-theme="light"]) .badge-verified {{
        background: #1a3324;
        color: #81c995;
      }}
    }}
    :root[data-theme="dark"] .badge-verified {{
      background: #1a3324;
      color: #81c995;
    }}
    .story-headline, .bc-headline {{
      font-family: "Noto Serif KR", Georgia, serif;
      font-size: 18.5px;
      font-weight: 700;
      margin: 0 0 10px;
      line-height: 1.4;
    }}
    .story-summary {{
      margin: 0 0 12px;
      font-size: 15.2px;
    }}
    .insight-box {{
      background: var(--surface-soft);
      padding: 12px 14px;
      border-radius: 6px;
      margin-bottom: 10px;
      font-size: 14.5px;
    }}
    .insight-title {{
      font-size: 12.5px;
      font-weight: 700;
      color: var(--accent);
      margin-bottom: 4px;
    }}
    .insight-box p {{ margin: 0; }}
    .checkpoint-box {{
      font-size: 14px;
      padding: 8px 12px;
      border-left: 3px solid var(--border-strong);
      margin-bottom: 10px;
    }}
    .checkpoint-label {{
      font-weight: 700;
      margin-right: 8px;
    }}
    .term-box {{
      background: var(--term-bg);
      padding: 9px 12px;
      border-radius: 6px;
      font-size: 13.8px;
      margin-bottom: 10px;
    }}
    .term-label {{
      font-weight: 700;
      color: var(--bc-accent);
      margin-right: 8px;
    }}
    .story-footer {{
      text-align: right;
      margin-top: 6px;
    }}
    .source-link {{
      font-size: 13px;
      color: var(--accent);
      text-decoration: none;
      font-weight: 500;
    }}
    .source-link:hover {{ text-decoration: underline; }}

    .mover-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 8px;
    }}
    .mover-name {{
      font-weight: 700;
      font-size: 16.5px;
    }}
    .mover-sym {{
      font-size: 13px;
      color: var(--text-muted);
      margin-left: 6px;
    }}
    .mover-quote {{
      font-variant-numeric: tabular-nums;
      font-size: 14.5px;
      font-weight: 600;
      display: flex;
      gap: 8px;
    }}
    .mover-reason {{
      margin: 0;
      font-size: 14.8px;
    }}

    .schedule-list {{
      list-style: none;
      padding: 0;
      margin: 0;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
    }}
    .schedule-item {{
      display: flex;
      gap: 14px;
      padding: 12px 16px;
      border-bottom: 1px solid var(--border);
    }}
    .schedule-item:last-child {{ border-bottom: none; }}
    .schedule-time {{
      min-width: 96px;
      font-size: 13px;
      font-weight: 700;
      color: var(--accent);
    }}
    .schedule-body p {{
      margin: 4px 0 0;
      font-size: 14px;
      color: var(--text-muted);
    }}

    .sources-list {{
      padding-left: 18px;
      font-size: 13.5px;
      color: var(--text-muted);
      columns: 2;
    }}
    @media (max-width: 600px) {{
      .sources-list {{ columns: 1; }}
    }}
    .sources-list a {{
      color: var(--text-muted);
      text-decoration: none;
    }}
    .sources-list a:hover {{ text-decoration: underline; }}

    .archive-list {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .archive-pill {{
      display: inline-block;
      padding: 6px 12px;
      border-radius: 999px;
      background: var(--surface);
      border: 1px solid var(--border);
      color: var(--text);
      font-size: 13px;
      text-decoration: none;
    }}
    .archive-pill:hover {{
      border-color: var(--accent);
      color: var(--accent);
    }}
    .empty-note {{
      color: var(--text-muted);
      font-size: 14.5px;
    }}
    .disclaimer {{
      margin-top: 28px;
      padding-top: 16px;
      border-top: 1px solid var(--border);
      font-size: 12.5px;
      color: var(--text-muted);
      line-height: 1.6;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header class="masthead">
      <div class="masthead-top">
        <span class="edition-tag">Morning Macro &amp; Blockchain Edition</span>
        <button class="theme-btn" id="themeToggle" type="button">다크/라이트 전환</button>
      </div>
      <h1 class="paper-title">모닝 브리핑 {date_title}</h1>
      <div class="masthead-sub">
        <span>{date_full}</span>
        <span>·</span>
        <span>직전 미국장 기준</span>
      </div>
    </header>

    {fallback_banner}

    <section class="takeaway">
      <div class="takeaway-label">오늘의 한 줄</div>
      <p>{_esc(briefing.get("one_line_takeaway"))}</p>
    </section>

    <section class="section">
      <h2 class="section-title">미국 증시 마감 &amp; 핵심 지표</h2>
      <div class="indices-grid">
        {indices_html}
      </div>
      <table class="market-table">
        <thead>
          <tr>
            <th>지표</th>
            <th style="text-align:right">현재 / 종가</th>
            <th style="text-align:right">전일 대비</th>
          </tr>
        </thead>
        <tbody>
          {macro_table_html}
        </tbody>
      </table>
      <p class="market-commentary">{_esc(briefing.get("market_commentary"))}</p>
    </section>

    <section class="section">
      <h2 class="section-title">거시경제 헤드라인 Top 5 심층 해설</h2>
      {macro_top5_html}
    </section>

    <section class="section">
      <h2 class="section-title">빅테크 · AI 종목 동향</h2>
      {bigtech_html}
    </section>

    <section class="section">
      <h2 class="section-title">블록체인 심층 브리핑</h2>
      <h3 class="subsection-title">1. 제도권 · 규제 · STO · RWA · 스테이블코인</h3>
      {bc_reg_html}
      <h3 class="subsection-title">2. 기술 · 개발 · 보안 이슈</h3>
      {bc_tech_html}
      <h3 class="subsection-title">3. 해외 속보 · 커뮤니티(X발) 화제</h3>
      {bc_buzz_html}
    </section>

    <section class="section">
      <h2 class="section-title">오늘 주목할 일정</h2>
      {schedule_html}
    </section>

    {archive_html}

    <section class="section">
      <h2 class="section-title">출처 목록</h2>
      <ul class="sources-list">
        {sources_html}
      </ul>
      <div class="disclaimer">
        본 브리핑은 투자 권유가 아니며 정보 제공 목적입니다. 시장 수치는 직전 거래일 Yahoo Finance 데이터 기준이며, 확인되지 않은 항목은 '확인 불가'로 표기했습니다.
      </div>
    </section>
  </div>

  <script>
    (function () {{
      const root = document.documentElement;
      const saved = localStorage.getItem("briefing-theme");
      if (saved === "dark" || saved === "light") root.setAttribute("data-theme", saved);
      document.getElementById("themeToggle").addEventListener("click", function () {{
        const isDark = root.getAttribute("data-theme") === "dark" ||
          (!root.getAttribute("data-theme") && window.matchMedia("(prefers-color-scheme: dark)").matches);
        const next = isDark ? "light" : "dark";
        root.setAttribute("data-theme", next);
        localStorage.setItem("briefing-theme", next);
      }});
    }})();
  </script>
</body>
</html>
"""


def write_briefing_site(
    docs_dir: Path,
    market: Dict[str, Any],
    briefing: Dict[str, Any],
    now_kst: datetime,
) -> Tuple[Path, Path]:
    """Write docs/briefings/briefing-YYYYMMDD.html and refresh docs/index.html."""
    briefings_dir = docs_dir / "briefings"
    briefings_dir.mkdir(parents=True, exist_ok=True)

    date_slug = now_kst.strftime("%Y%m%d")
    daily_filename = f"briefing-{date_slug}.html"
    daily_path = briefings_dir / daily_filename

    # Collect existing editions for archive navigation
    existing_files = sorted(
        {p.name for p in briefings_dir.glob("briefing-*.html")} | {daily_filename},
        reverse=True,
    )

    def _label_from_filename(fname: str) -> str:
        stem = fname.replace("briefing-", "").replace(".html", "")
        if len(stem) == 8 and stem.isdigit():
            return f"{stem[0:4]}.{stem[4:6]}.{stem[6:8]}"
        return stem

    archive_for_daily = [(_label_from_filename(f), f) for f in existing_files]
    archive_for_index = [(_label_from_filename(f), f"briefings/{f}") for f in existing_files]

    daily_html = render_briefing_html(market, briefing, now_kst, archive_for_daily)
    daily_path.write_text(daily_html, encoding="utf-8")

    index_html = render_briefing_html(market, briefing, now_kst, archive_for_index)
    index_path = docs_dir / "index.html"
    index_path.write_text(index_html, encoding="utf-8")

    return daily_path, index_path
