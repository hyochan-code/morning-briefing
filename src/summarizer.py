"""Gemini free-tier editorial summarizer with strict fact-verification and anti-repeat rules."""

from datetime import datetime, timedelta, timezone
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from google import genai
from google.genai import types

from collector import Article


KST = timezone(timedelta(hours=9))

DEFAULT_MODEL_CANDIDATES = [
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
]

CATEGORY_LABELS = {
    "macro": "거시경제 (미국/글로벌 + 한국)",
    "bigtech_calendar": "빅테크·AI 종목 동향 & 경제지표/실적 일정",
    "regulation_rwa": "블록체인 제도권·규제·STO·RWA·스테이블코인",
    "tech_dev": "블록체인 기술·개발·보안 이슈",
    "buzz": "해외 속보·X/커뮤니티 화제",
}

SYSTEM_INSTRUCTION = """당신은 한국 대학생 독자를 위한 프리미엄 경제·블록체인 모닝 브리핑 에디터입니다.
반드시 아래 원칙을 철저히 지키세요:

1. 엄격한 팩트 검증 (가장 중요):
   - 제공된 [실측 시장 데이터]와 [수집된 기사 목록]에 실제로 적힌 내용만 사용하세요.
   - 기사마다 `[검증: 본문확인]` 또는 `[검증: N개 매체 교차확인]` 태그가 붙은 기사를 **최우선 선정**하세요.
   - `[원문 본문 발췌]`가 있는 기사는 반드시 본문 내용을 근거로 정확한 사실·수치만 요약하세요.
   - `[검증: 요약만확인]` 기사는 제목·요약에 명시된 사실 범위 밖으로 절대 추측하거나 세부 수치를 지어내지 마세요. 근거가 불충분하거나 낚시성·홍보성·단순 의견 글이면 아예 제외하세요.
   - 확인되지 않은 수치·시점·원인은 절대 추정하지 말고 "확인 불가"로 처리하세요.
   - 모든 기사의 `url`, `source`, `published_kst`는 입력 목록에 있는 값을 그대로 정확히 복사하세요.

2. 신선도 & 중복 기사 엄격 차단:
   - `[최근 3일간 이미 다룬 이슈]`에 포함된 사건은 **단순 재탕 금지**입니다. 어제와 똑같은 발표·해킹·합의 내용을 다른 매체가 뒤늦게 보도한 경우 절대 다시 넣지 마세요. (단, 오늘 새로 확인된 후속 조치·수치 변화·결론 번복 등 명백한 신규 진전이 있을 때만 "[후속]"으로 다루세요.)
   - "올해의 TOP 10", "연말 결산", "한 해 돌아보기" 같은 과거 회고·결산 기사는 피하고, **최근 24시간 내 새로 발생한 속보·지표·정책·기술 이벤트**만 우선 선정하세요.
   - 해당 카테고리에 최근 24시간 내 검증된 신규 기사가 적으면 억지로 개수를 채우지 말고 확실한 기사만 선별하세요.

3. 문체와 저작권:
   - 정중하고 읽기 편한 존댓말(~습니다, ~입니다)을 사용하세요.
   - 깊이 있는 프리미엄 경제 해설 톤(간결한 리드, 맥락 설명, 시사점 중심)을 유지하되 과장된 표현은 피하세요. 특정 언론사 브랜드명·로고는 넣지 마세요.
   - 기사 원문을 그대로 번역하지 말고 직접 재구성해 요약·해설하세요. 직접 인용은 기사당 최대 1개, 15단어 미만으로 제한합니다.
   - 특정 종목이나 가상자산의 매수·매도를 절대 권유하지 마세요.

4. 섹션별 편집 기준:
   - [미국 증시 마감 해설]: 실측 시장 수치와 거시 기사를 바탕으로 등락 원인을 2~3문장으로 명쾌하게 해설하세요.
   - [거시경제 헤드라인 Top 5 심층 해설]: 미국 연준·금리·물가·고용·증시·관세·유가·환율·한국 경제 등 전반적인 핵심 거시경제 기사 최대 5건을 선정하세요.
   - [빅테크·AI 종목 동향]: NVDA·MSFT·AAPL·GOOGL·AMZN·META·TSLA 중 입력 기사에서 구체적 뉴스가 확인된 종목만 골라 1~2문장으로 정리하세요.
   - [블록체인 심층 브리핑]:
     * `regulation_rwa`: 국내외 규제, 금융당국, STO, RWA, 스테이블코인, 기관 채택 (2~4건)
     * `tech_dev`: 복잡한 DeFi 수익률/파밍 소식 제외. 메인넷 업그레이드·L2·ZK·PQC·지갑/인프라·보안/해킹 위주 (2~4건). 전문 용어가 나오면 `term_note`에 초보자 눈높이의 1줄 풀이를 반드시 작성하세요.
     * `buzz`: 크립토 커뮤니티/X발 굵직한 속보·화제 (1~3건). 미확인 루머·커뮤니티 반응은 `[커뮤니티 화제]` 표기.
   - [오늘 주목할 일정]: 입력 기사에서 명확히 확인된 경제지표·실적·블록체인 일정만 넣고, 없으면 빈 배열로 두세요.

5. 반드시 지정된 JSON 형식으로만 응답하세요.
"""


def _format_market_for_prompt(market: Dict[str, Any]) -> str:
    lines = [
        f"수집 시각: {market.get('fetched_at_kst', '')}",
        f"Yahoo Finance 접속 가능 여부: {market.get('yahoo_accessible', False)}",
    ]
    for group_name in ("indices", "macro_crypto", "bigtech"):
        lines.append(f"\n[{group_name}]")
        for q in market.get("groups", {}).get(group_name, []):
            lines.append(
                f"- {q['label']} ({q['symbol']}): {q['price_display']} | 등락: {q['change_display']}"
            )
    return "\n".join(lines)


def _verification_tag(art: Article) -> str:
    tags: List[str] = []
    if art.body_verified:
        tags.append("본문확인")
    if art.corroboration_count >= 2:
        tags.append(f"{art.corroboration_count}개 매체 교차확인")
    if not tags:
        tags.append("요약만확인")
    return " · ".join(tags)


def _format_articles_for_prompt(grouped: Dict[str, List[Article]], max_per_cat: int = 20) -> str:
    blocks: List[str] = []
    for cat in ("macro", "bigtech_calendar", "regulation_rwa", "tech_dev", "buzz"):
        label = CATEGORY_LABELS[cat]
        items = grouped.get(cat, [])[:max_per_cat]
        lines = [f"### [{cat}] {label} ({len(items)}건)"]
        for idx, art in enumerate(items, 1):
            ts = (
                art.published_at.astimezone(KST).strftime("%m/%d %H:%M")
                if art.published_at
                else "확인 불가"
            )
            v_tag = _verification_tag(art)
            line = (
                f"{idx}. [{art.lang.upper()}] [{v_tag}] {art.title} "
                f"| 출처: {art.source} | 발행: {ts} KST | URL: {art.link}"
            )
            if art.body_excerpt:
                line += f"\n   [원문 본문 발췌] {art.body_excerpt}"
            elif art.summary:
                line += f"\n   [RSS 요약] {art.summary}"
            lines.append(line)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _build_user_prompt(
    market: Dict[str, Any],
    grouped: Dict[str, List[Article]],
    recent_headlines: Optional[List[str]] = None,
) -> str:
    today_str = datetime.now(KST).strftime("%Y년 %m월 %d일 (%a) %H:%M KST")
    market_text = _format_market_for_prompt(market)
    corpus = _format_articles_for_prompt(grouped)

    history_block = ""
    if recent_headlines:
        history_lines = "\n".join(f"- {h}" for h in recent_headlines[:45])
        history_block = f"""
---
[최근 3일간 이미 다룬 이슈 — 단순 재탕 절대 금지, 명확한 신규 후속 진전만 허용]
{history_lines}
"""

    return f"""현재 시각은 {today_str}입니다.
아래 실측 시장 데이터와 최근 24시간 내 검증된 뉴스 목록을 바탕으로 오늘의 프리미엄 경제·블록체인 모닝 브리핑 JSON을 작성하세요.

반환할 JSON 구조:
{{
  "one_line_takeaway": "오늘 거시경제와 블록체인 흐름을 아우르는 한 문장 요약",
  "market_commentary": "직전 미국 증시 마감과 금리·환율·유가·비트코인 흐름의 핵심 원인 해설 (2~3문장, 존댓말)",
  "macro_top5": [
    {{
      "headline": "굵은 결론형 헤드라인",
      "region": "글로벌 또는 한국",
      "published_kst": "입력 목록의 발행 시각 그대로 (예: 12/27 06:15)",
      "verification": "본문 검증 / 교차 검증 / 요약 확인 중 입력 태그에 맞게 선택",
      "summary": "원문 근거 기반 핵심 요약 2~3문장",
      "why_it_matters": "왜 중요한가 2~3문장",
      "check_point": "앞으로 지켜볼 체크 포인트 1~2줄",
      "source": "원문 출처명",
      "url": "원문 URL"
    }}
  ],
  "bigtech_movers": [
    {{
      "symbol": "NVDA",
      "name": "엔비디아",
      "reason": "주가 움직임과 확인된 뉴스 1~2문장",
      "source": "원문 출처명",
      "url": "원문 URL"
    }}
  ],
  "blockchain": {{
    "regulation_rwa": [
      {{
        "headline": "굵은 헤드라인",
        "tag": "규제 / STO / RWA / 스테이블코인 / 기관 중 택1",
        "published_kst": "입력 목록의 발행 시각 그대로",
        "verification": "본문 검증 / 교차 검증 / 요약 확인 중 선택",
        "summary": "원문 근거 기반 핵심 요약 2문장",
        "why_it_matters": "왜 중요한가 1~2문장",
        "check_point": "체크 포인트 1줄",
        "term_note": "어려운 용어가 있으면 쉬운 1줄 풀이 (없으면 빈 문자열)",
        "source": "원문 출처명",
        "url": "원문 URL"
      }}
    ],
    "tech_dev": [
      {{
        "headline": "굵은 헤드라인",
        "tag": "업그레이드 / L2 / 보안 / 인프라 / ZK·PQC 중 택1",
        "published_kst": "입력 목록의 발행 시각 그대로",
        "verification": "본문 검증 / 교차 검증 / 요약 확인 중 선택",
        "summary": "원문 근거 기반 핵심 요약 2문장 (DeFi 파밍 용어 지양)",
        "why_it_matters": "기술적 의미와 영향 1~2문장",
        "check_point": "체크 포인트 1줄",
        "term_note": "전문 용어 1줄 쉬운 풀이",
        "source": "원문 출처명",
        "url": "원문 URL"
      }}
    ],
    "buzz": [
      {{
        "headline": "굵은 헤드라인 (미확인/커뮤니티 반응이면 [커뮤니티 화제] 표기)",
        "published_kst": "입력 목록의 발행 시각 그대로",
        "verification": "본문 검증 / 교차 검증 / 커뮤니티 화제 중 선택",
        "summary": "핵심 내용과 반응 1~2문장",
        "term_note": "필요시 1줄 용어 풀이 (없으면 빈 문자열)",
        "source": "원문 출처명",
        "url": "원문 URL"
      }}
    ]
  }},
  "today_schedule": [
    {{
      "time_or_window": "확인된 발표 시점 또는 '오늘 예정'",
      "event": "확인된 경제지표 발표·실적·블록체인 주요 일정",
      "note": "왜 주목해야 하는지 1줄"
    }}
  ]
}}

---
[실측 시장 데이터]
{market_text}
{history_block}
---
[최근 24시간 수집·검증된 기사 목록]
{corpus}
"""


def _extract_json(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    return json.loads(cleaned)


def _discover_fallback_flash_models(client: genai.Client) -> List[str]:
    discovered: List[str] = []
    skip_tokens = ("omni", "tts", "audio", "image", "robotics", "computer-use", "live")
    try:
        for model in client.models.list():
            name = (getattr(model, "name", "") or "").replace("models/", "")
            low = name.lower()
            if any(tok in low for tok in skip_tokens):
                continue
            methods = getattr(model, "supported_actions", None) or getattr(
                model, "supported_generation_methods", []
            )
            if "flash" in low and "gemini" in low:
                if not methods or "generateContent" in methods:
                    discovered.append(name)
    except Exception:
        return []
    return sorted(discovered, reverse=True)


def summarize_briefing(
    market: Dict[str, Any],
    grouped: Dict[str, List[Article]],
    recent_headlines: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Call Gemini free-tier API with automatic model fallback and 503 retry backoff."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 환경 변수가 설정되지 않았습니다.")

    client = genai.Client(api_key=api_key)
    prompt = _build_user_prompt(market, grouped, recent_headlines=recent_headlines)

    preferred = os.environ.get("GEMINI_MODEL", "").strip()
    candidates: List[str] = []
    if preferred:
        candidates.append(preferred)
    for m in DEFAULT_MODEL_CANDIDATES:
        if m not in candidates:
            candidates.append(m)

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0.15,
        response_mime_type="application/json",
    )

    last_error: Optional[Exception] = None

    def _try_models(model_list: List[str]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        nonlocal last_error
        retryable_503: List[str] = []
        for model_name in model_list:
            try:
                print(f"[summarizer] Trying Gemini model: {model_name}")
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                if not response.text:
                    raise RuntimeError(f"Empty response from {model_name}")
                data = _extract_json(response.text)
                data["_model_used"] = model_name
                return data, []
            except Exception as exc:
                msg = str(exc)
                print(f"[summarizer] Model {model_name} failed: {msg}")
                last_error = exc
                if "503" in msg or "UNAVAILABLE" in msg:
                    retryable_503.append(model_name)
        return None, retryable_503

    result, retryable = _try_models(candidates)
    if result is not None:
        return result

    dynamic_models = [
        m for m in _discover_fallback_flash_models(client) if m not in candidates
    ]
    if dynamic_models:
        result, dyn_retryable = _try_models(dynamic_models[:5])
        if result is not None:
            return result
        retryable.extend(dyn_retryable)

    for attempt, wait_sec in enumerate((12, 25), 1):
        if not retryable:
            break
        print(
            f"[summarizer] Temporary 503 spike on {retryable}; retrying in {wait_sec}s (attempt {attempt}/2)..."
        )
        time.sleep(wait_sec)
        result, retryable = _try_models(retryable)
        if result is not None:
            return result

    raise RuntimeError(f"모든 Gemini 모델 호출에 실패했습니다. 마지막 오류: {last_error}")
