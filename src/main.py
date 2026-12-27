"""Entry point for the daily Morning Macro & Blockchain Briefing pipeline."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

from collector import collect_articles
from history import load_recent_history
from html_renderer import write_briefing_site
from market_data import fetch_market_snapshot
from summarizer import summarize_briefing
from telegram_sender import render_telegram_digest, send_telegram_messages
from verifier import verify_articles


KST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "docs"


def _resolve_briefing_url(daily_filename: str, now_kst: datetime) -> str:
    """Resolve GitHub Pages URL with a lightweight cache-buster for Telegram in-app browsers."""
    version_q = f"?v={now_kst.strftime('%H%M')}"
    explicit = os.environ.get("PAGES_BASE_URL", "").strip().rstrip("/")
    if explicit:
        return f"{explicit}/briefings/{daily_filename}{version_q}"

    gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" in gh_repo:
        owner, repo = gh_repo.split("/", 1)
        if repo.lower() == f"{owner.lower()}.github.io":
            return f"https://{owner}.github.io/briefings/{daily_filename}{version_q}"
        return f"https://{owner}.github.io/{repo}/briefings/{daily_filename}{version_q}"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Daily Premium Macro & Blockchain Morning Briefing"
    )
    parser.add_argument(
        "--hours",
        type=int,
        default=24,
        help="Strict lookback window in hours for RSS articles (default: 24)",
    )
    parser.add_argument(
        "--skip-if-published-today",
        action="store_true",
        help="Exit cleanly without running if today's KST briefing HTML already exists",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch & verify market quotes and RSS feeds only (no Gemini API or Telegram)",
    )
    parser.add_argument(
        "--sample-html",
        action="store_true",
        help="Generate a sample HTML page from fetched market data + placeholder text (no Gemini API)",
    )
    parser.add_argument(
        "--no-telegram",
        action="store_true",
        help="Generate full HTML with Gemini API but skip sending Telegram notification",
    )
    parser.add_argument(
        "--save-digest",
        type=str,
        default="",
        help="Save rendered Telegram messages JSON to this path instead of sending immediately",
    )
    parser.add_argument(
        "--send-digest",
        type=str,
        default="",
        help="Send previously saved Telegram messages JSON and exit",
    )
    args = parser.parse_args()

    if args.send_digest:
        digest_path = Path(args.send_digest)
        if not digest_path.exists():
            print("[main] No saved digest file found (likely skipped). Exiting.")
            return 0
        messages = json.loads(digest_path.read_text(encoding="utf-8"))
        print(f"[main] Sending saved Telegram digest ({len(messages)} chunk(s))...")
        send_telegram_messages(messages)
        print("[main] Done!")
        return 0

    now_kst = datetime.now(KST)
    today_file = DOCS_DIR / "briefings" / f"briefing-{now_kst.strftime('%Y%m%d')}.html"
    if args.skip_if_published_today and today_file.exists():
        print(
            f"[main] Today's briefing ({today_file.name}) was already published. Skipping fallback run."
        )
        return 0

    print(f"[main] Running Morning Briefing at {now_kst.strftime('%Y-%m-%d %H:%M KST')}")

    # Load last 3 days of published briefings to block repeats
    history = load_recent_history(DOCS_DIR, now_kst, lookback_days=3)
    print(
        f"[main] Loaded 3-day history: {len(history['urls'])} URLs, "
        f"{len(history['headlines'])} headlines to avoid repeating"
    )

    print("[main] 1/5 Fetching verified market data (Yahoo Finance + fallbacks)...")
    market = fetch_market_snapshot()
    print(
        f"  - Quotes available: {market['available_count']}/{market['total_count']} "
        f"(yahoo_accessible={market['yahoo_accessible']})"
    )
    if market["errors"]:
        for err in market["errors"]:
            print(f"  ! {err}")

    print(f"[main] 2/5 Collecting fresh news from the last {args.hours} hours (undated/repeats blocked)...")
    grouped, errors, collect_stats = collect_articles(
        hours=args.hours,
        exclude_urls=history["urls"],
        exclude_title_keys=history["title_keys"],
    )
    print(
        f"  - Filtered out: {collect_stats['dropped_old_or_undated']} old/undated, "
        f"{collect_stats['dropped_history_or_dup']} duplicate/recent-history"
    )
    for cat, items in grouped.items():
        print(f"  - {cat}: {len(items)} fresh articles")
    if errors:
        print(f"  ! Non-fatal feed warnings ({len(errors)}):")
        for err in errors:
            print(f"    * {err}")

    total_articles = sum(len(items) for items in grouped.values())
    if total_articles == 0:
        print("[main] ERROR: No fresh articles collected from any feed.", file=sys.stderr)
        return 1

    print("[main] 3/5 Verifying article content, real publish dates, and cross-source corroboration...")
    grouped, verify_stats = verify_articles(grouped, max_age_hours=max(args.hours, 30))
    print(
        f"  - Body verified: {verify_stats['body_verified']}, "
        f"Cross-corroborated (2+ outlets): {verify_stats['corroborated']}, "
        f"Stale page dates dropped: {verify_stats['stale_dropped']}"
    )

    if args.dry_run:
        print("\n[dry-run] Market snapshot:")
        for group_name, quotes in market["groups"].items():
            print(f"  [{group_name}]")
            for q in quotes:
                print(f"    - {q['label']}: {q['price_display']} ({q['change_display']})")
        print("\n[dry-run] Sample verified headlines:")
        for cat, items in grouped.items():
            print(f"  [{cat}]")
            for art in items[:4]:
                v = "BODY" if art.body_verified else ("XREF" if art.corroboration_count >= 2 else "RSS")
                ts = art.published_at.astimezone(KST).strftime("%m/%d %H:%M") if art.published_at else "?"
                print(f"    * [{art.lang}|{v}|{ts}] {art.title} ({art.source})")
        return 0

    if args.sample_html:
        briefing = _build_sample_briefing(grouped)
    else:
        print("[main] 4/5 Generating verified editorial briefing with Gemini API...")
        briefing = summarize_briefing(
            market, grouped, recent_headlines=history["headlines"]
        )
        print(f"  - Model used: {briefing.get('_model_used', 'unknown')}")

    print("[main] 5/5 Rendering newspaper HTML...")
    daily_path, index_path = write_briefing_site(DOCS_DIR, market, briefing, now_kst)
    print(f"  - Daily page: {daily_path}")
    print(f"  - Index page: {index_path}")

    briefing_url = _resolve_briefing_url(daily_path.name, now_kst)
    messages = render_telegram_digest(briefing, now_kst, briefing_url=briefing_url)

    if args.save_digest:
        Path(args.save_digest).write_text(
            json.dumps(messages, ensure_ascii=False), encoding="utf-8"
        )
        print(f"[main] Saved Telegram digest to {args.save_digest}")
        return 0

    if args.no_telegram or args.sample_html:
        print("\n========== TELEGRAM DIGEST PREVIEW ==========")
        for msg in messages:
            print(msg)
        print("=============================================")
        return 0

    print("[main] Sending digest to Telegram...")
    send_telegram_messages(messages)
    print("[main] Done!")
    return 0


def _build_sample_briefing(grouped):
    """Build an offline preview JSON from collected headlines for local layout checks."""
    def _pick(cat, n):
        return grouped.get(cat, [])[:n]

    def _ts(a):
        return a.published_at.astimezone(KST).strftime("%m/%d %H:%M") if a.published_at else ""

    return {
        "one_line_takeaway": "샘플 미리보기 모드입니다. 실제 실행 시 Gemini 무료 API가 한국어 심층 해설을 생성합니다.",
        "market_commentary": "직전 미국 증시와 금리·환율·유가·가상자산 실측 수치가 상단 표에 자동 반영됩니다.",
        "macro_top5": [
            {
                "headline": a.title,
                "region": "한국" if a.lang == "ko" else "글로벌",
                "published_kst": _ts(a),
                "verification": "본문 검증" if a.body_verified else "요약 확인",
                "summary": a.body_excerpt[:140] or a.summary or "핵심 요약 영역입니다.",
                "why_it_matters": "거시경제 맥락과 시사점 영역입니다.",
                "check_point": "향후 발표될 지표와 시장 반응을 점검합니다.",
                "source": a.source,
                "url": a.link,
            }
            for a in _pick("macro", 5)
        ],
        "bigtech_movers": [],
        "blockchain": {
            "regulation_rwa": [
                {
                    "headline": a.title,
                    "tag": "제도·규제",
                    "published_kst": _ts(a),
                    "verification": "본문 검증" if a.body_verified else "요약 확인",
                    "summary": a.summary or "핵심 요약 영역입니다.",
                    "why_it_matters": "제도권 채택 및 규제 방향성 해설입니다.",
                    "check_point": "후속 법안 일정을 확인합니다.",
                    "term_note": "",
                    "source": a.source,
                    "url": a.link,
                }
                for a in _pick("regulation_rwa", 3)
            ],
            "tech_dev": [],
            "buzz": [],
        },
        "today_schedule": [],
    }


if __name__ == "__main__":
    raise SystemExit(main())
