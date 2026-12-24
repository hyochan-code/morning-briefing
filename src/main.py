"""Entry point for the daily Morning Macro & Blockchain Briefing pipeline."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

from collector import collect_articles
from html_renderer import write_briefing_site
from market_data import fetch_market_snapshot
from summarizer import summarize_briefing
from telegram_sender import render_telegram_digest, send_telegram_messages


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
        default=36,
        help="Lookback window in hours for RSS articles (default: 36)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch market quotes & RSS feeds only (no Gemini API or Telegram)",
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
        messages = json.loads(digest_path.read_text(encoding="utf-8"))
        print(f"[main] Sending saved Telegram digest ({len(messages)} chunk(s))...")
        send_telegram_messages(messages)
        print("[main] Done!")
        return 0

    now_kst = datetime.now(KST)
    print(f"[main] Running Morning Briefing at {now_kst.strftime('%Y-%m-%d %H:%M KST')}")

    print("[main] 1/4 Fetching verified market data (Yahoo Finance)...")
    market = fetch_market_snapshot()
    print(
        f"  - Quotes available: {market['available_count']}/{market['total_count']} "
        f"(yahoo_accessible={market['yahoo_accessible']})"
    )
    if market["errors"]:
        for err in market["errors"]:
            print(f"  ! {err}")

    print(f"[main] 2/4 Collecting news from the last {args.hours} hours...")
    grouped, errors = collect_articles(hours=args.hours)
    total_articles = sum(len(items) for items in grouped.values())
    for cat, items in grouped.items():
        print(f"  - {cat}: {len(items)} articles")
    if errors:
        print(f"  ! Non-fatal feed warnings ({len(errors)}):")
        for err in errors:
            print(f"    * {err}")

    if args.dry_run:
        print("\n[dry-run] Market snapshot:")
        for group_name, quotes in market["groups"].items():
            print(f"  [{group_name}]")
            for q in quotes:
                print(f"    - {q['label']}: {q['price_display']} ({q['change_display']})")
        print("\n[dry-run] Sample headlines:")
        for cat, items in grouped.items():
            print(f"  [{cat}]")
            for art in items[:4]:
                print(f"    * [{art.lang}] {art.title} ({art.source})")
        return 0

    if total_articles == 0:
        print("[main] ERROR: No articles collected from any feed.", file=sys.stderr)
        return 1

    if args.sample_html:
        briefing = _build_sample_briefing(grouped)
    else:
        print("[main] 3/4 Generating editorial briefing with Gemini API...")
        briefing = summarize_briefing(market, grouped)
        print(f"  - Model used: {briefing.get('_model_used', 'unknown')}")

    print("[main] 4/4 Rendering newspaper HTML...")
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

    return {
        "one_line_takeaway": "샘플 미리보기 모드입니다. 실제 실행 시 Gemini 무료 API가 한국어 심층 해설을 생성합니다.",
        "market_commentary": "직전 미국 증시와 금리·환율·유가·가상자산 실측 수치가 상단 표에 자동 반영되며, 실제 실행 시 이곳에 2~3문장의 원인 해설이 들어갑니다.",
        "macro_top5": [
            {
                "headline": a.title,
                "region": "한국" if a.lang == "ko" else "글로벌",
                "summary": a.summary or "실제 실행 시 핵심 요약 2~3문장이 생성됩니다.",
                "why_it_matters": "실제 실행 시 거시경제 맥락과 시사점 2~3문장이 생성됩니다.",
                "check_point": "향후 발표될 지표와 시장 반응을 점검할 필요가 있습니다.",
                "source": a.source,
                "url": a.link,
            }
            for a in _pick("macro", 5)
        ],
        "bigtech_movers": [
            {
                "symbol": "NVDA",
                "name": "엔비디아",
                "reason": a.title,
                "source": a.source,
                "url": a.link,
            }
            for a in _pick("bigtech_calendar", 1)
        ],
        "blockchain": {
            "regulation_rwa": [
                {
                    "headline": a.title,
                    "tag": "제도·규제",
                    "summary": a.summary or "핵심 요약 영역입니다.",
                    "why_it_matters": "제도권 채택 및 규제 방향성 해설 영역입니다.",
                    "check_point": "후속 법안 및 기관 참여 여부를 주시해야 합니다.",
                    "term_note": "RWA(실물자산 토큰화): 채권·부동산 등 실물 자산을 블록체인 토큰 형태로 발행·거래하는 방식입니다.",
                    "source": a.source,
                    "url": a.link,
                }
                for a in _pick("regulation_rwa", 3)
            ],
            "tech_dev": [
                {
                    "headline": a.title,
                    "tag": "기술·개발",
                    "summary": a.summary or "핵심 요약 영역입니다.",
                    "why_it_matters": "네트워크 확장성·보안 관점의 기술적 의미가 정리됩니다.",
                    "check_point": "테스트넷·메인넷 적용 일정을 확인합니다.",
                    "term_note": "레이어2(L2): 이더리움 같은 메인 체인 바깥에서 거래를 빠르게 처리해 수수료를 낮추는 보조 네트워크입니다.",
                    "source": a.source,
                    "url": a.link,
                }
                for a in _pick("tech_dev", 3)
            ],
            "buzz": [
                {
                    "headline": f"[커뮤니티 화제] {a.title}",
                    "summary": a.summary or "커뮤니티 및 해외 속보 요약 영역입니다.",
                    "term_note": "",
                    "source": a.source,
                    "url": a.link,
                }
                for a in _pick("buzz", 2)
            ],
        },
        "today_schedule": [
            {
                "time_or_window": "오늘 예정",
                "event": "실제 실행 시 확인된 미국 경제지표·실적 일정이 표시됩니다.",
                "note": "확인된 일정이 없을 경우 안내 문구로 대체됩니다.",
            }
        ],
    }


if __name__ == "__main__":
    raise SystemExit(main())
