"""Gemini free-tier editorial summarizer producing structured JSON for newspaper HTML & Telegram."""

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
반드시 아래 원칙을 지키세요:

1. 문체와 저작권:
   - 정중하고 읽기 편한 존댓말(~습니다, ~입니다)을 사용하세요.
   - 깊이 있는 프리미엄 경제지 해설 톤(간결한 리드, 맥락 설명, 시사점 중심)으로 쓰되 과장된 표현은 피하세요. 특정 언론사 브랜드명이나 로고 표현은 넣지 마세요.
   - 기사 원문을 그대로 번역하지 말고 반드시 직접 재구성한 문장으로 요약·해설하세요. 직접 인용은 기사당 최대 1개, 15단어 미만으로 제한합니다.
   - 특정 종목이나 가상자산의 매수·매도를 절대 권유하지 마세요.

2. 사실 검증 원칙:
   - 제공된 [실측 시장 데이터]와 [수집된 기사 목록]에 있는 사실과 수치만 사용하세요.
   - 수치를 절대 추정하거나 지어내지 마세요. 확인되지 않은 값은 "확인 불가"로 처리하세요.
   - 모든 기사의 `url`과 `source`는 입력 목록에 있는 값을 그대로 사용하세요.

3. 섹션별 편집 기준:
   - [미국 증시 마감 해설]: 제공된 지수·금리·환율·유가·비트코인 실측 수치와 거시 기사를 바탕으로 등락 원인을 2~3문장으로 명쾌하게 해설하세요.
   - [거시경제 헤드라인 Top 5 심층 해설]: 크립토에 한정하지 말고 미국 연준·금리·물가·고용·증시·관세·유가·환율·한국 경제 등 **전반적인 핵심 거시경제 기사 5건**을 선정하세요. 각 기사는 (a) 굵은 헤드라인, (b) 핵심 요약 2~3문장, (c) 왜 중요한가 2~3문장, (d) 체크 포인트 1~2줄, (e) 원문 출처·링크를 모두 포함해야 합니다.
   - [빅테크·AI 종목 동향]: NVDA·MSFT·AAPL·GOOGL·AMZN·META·TSLA 중 제공된 뉴스나 뚜렷한 주가 움직임이 확인된 종목만 골라 1~2문장으로 이유를 정리하세요. 뉴스가 없는 종목은 억지로 넣지 마세요.
   - [블록체인 심층 브리핑]:
     * `regulation_rwa` (제도권·규제·STO·RWA·스테이블코인): 국내외 금융당국 규제, 토큰증권(STO), 실물자산 토큰화(RWA), 스테이블코인, 기관 채택 이슈 3~4건 (핵심 요약 + 왜 중요한가 + 체크 포인트).
     * `tech_dev` (기술·개발·보안): 독자는 DeFi(디파이)에 익숙하지 않으므로 복잡한 디파이 수익률/파밍 기사는 제외하고 **메인넷 업그레이드, 레이어2(L2), 영지식증명(ZK), 양자내성(PQC), 지갑·인프라, 주요 보안·해킹 이슈** 2~4건만 고르세요. 전문 용어가 나오면 `term_note`에 초보자도 이해할 수 있는 쉬운 1줄 풀이를 반드시 작성하세요.
     * `buzz` (해외·커뮤니티/X발 화제): 크립토 커뮤니티·X에서 주목받는 굵직한 이슈 2~3건. 공식 확인 전 루머나 커뮤니티 반응은 `[커뮤니티 화제]` 또는 `[미확인]`을 명시하세요.
   - [오늘 주목할 일정]: 입력 기사에서 명확히 확인된 경제지표 발표·실적·블록체인 일정만 넣으세요. 확인된 일정이 없으면 빈 배열로 두세요.

4. 반드시 지정된 JSON 형식으로만 출력하세요.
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


def _format_articles_for_prompt(grouped: Dict[str, List[Article]], max_per_cat: int = 24) -> str:
    blocks: List[str] = []
    for cat in ("macro", "bigtech_calendar", "regulation_rwa", "tech_dev", "buzz"):
        label = CATEGORY_LABELS[cat]
        items = grouped.get(cat, [])[:max_per_cat]
        lines = [f"### [{cat}] {label} ({len(items)}건)"]
        for idx, art in enumerate(items, 1):
            ts = (
                art.published_at.astimezone(KST).strftime("%m/%d %H:%M")
                if art.published_at
                else "시간미상"
            )
            snippet = f" | 요약: {art.summary}" if art.summary else ""
            lines.append(
                f"{idx}. [{art.lang.upper()}] {art.title} | 출처: {art.source} | {ts} | URL: {art.link}{snippet}"
            )
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _build_user_prompt(market: Dict[str, Any], grouped: Dict[str, List[Article]]) -> str:
    today_str = datetime.now(KST).strftime("%Y년 %m월 %d일 (%a)")
    market_text = _format_market_for_prompt(market)
    corpus = _format_articles_for_prompt(grouped)
    return f"""오늘은 {today_str} (Asia/Seoul)입니다.
아래 실측 시장 데이터와 최근 뉴스 목록을 바탕으로 오늘의 프리미엄 경제·블록체인 모닝 브리핑 JSON을 작성하세요.

반환할 JSON 구조:
{{
  "one_line_takeaway": "오늘 글로벌 거시경제와 블록체인 시장 분위기를 아우르는 한 문장 요약",
  "market_commentary": "직전 미국 증시 마감(S&P500·나스닥·다우)과 금리·환율·유가·비트코인 흐름의 핵심 등락 원인 해설 (2~3문장, 존댓말)",
  "macro_top5": [
    {{
      "headline": "굵은 결론형 헤드라인",
      "region": "글로벌 또는 한국",
      "summary": "핵심 요약 2~3문장",
      "why_it_matters": "왜 중요한가 2~3문장 (맥락과 시사점)",
      "check_point": "앞으로 지켜볼 체크 포인트 1~2줄",
      "source": "원문 출처명",
      "url": "원문 URL"
    }}
  ],
  "bigtech_movers": [
    {{
      "symbol": "NVDA",
      "name": "엔비디아",
      "reason": "주가 움직임과 핵심 뉴스 1~2문장",
      "source": "원문 출처명",
      "url": "원문 URL"
    }}
  ],
  "blockchain": {{
    "regulation_rwa": [
      {{
        "headline": "굵은 헤드라인",
        "tag": "규제 / STO / RWA / 스테이블코인 / 기관 중 택1",
        "summary": "핵심 요약 2문장",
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
        "summary": "핵심 요약 2문장 (DeFi 전문 용어 지양)",
        "why_it_matters": "기술적 의미와 영향 1~2문장",
        "check_point": "체크 포인트 1줄",
        "term_note": "전문 용어 1줄 쉬운 풀이 (가능하면 초보자 눈높이로 작성)",
        "source": "원문 출처명",
        "url": "원문 URL"
      }}
    ],
    "buzz": [
      {{
        "headline": "굵은 헤드라인 (미확인/커뮤니티 반응이면 [커뮤니티 화제] 표기)",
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

---
[수집된 기사 목록]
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
    market: Dict[str, Any], grouped: Dict[str, List[Article]]
) -> Dict[str, Any]:
    """Call Gemini free-tier API with automatic model fallback and 503 retry backoff."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 환경 변수가 설정되지 않았습니다.")

    client = genai.Client(api_key=api_key)
    prompt = _build_user_prompt(market, grouped)

    preferred = os.environ.get("GEMINI_MODEL", "").strip()
    candidates: List[str] = []
    if preferred:
        candidates.append(preferred)
    for m in DEFAULT_MODEL_CANDIDATES:
        if m not in candidates:
            candidates.append(m)

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0.2,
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

    # Try dynamically discovered text flash models
    dynamic_models = [
        m for m in _discover_fallback_flash_models(client) if m not in candidates
    ]
    if dynamic_models:
        result, dyn_retryable = _try_models(dynamic_models[:5])
        if result is not None:
            return result
        retryable.extend(dyn_retryable)

    # Backoff retry up to 2 rounds if models only failed due to temporary 503 demand spikes
    for attempt, wait_sec in enumerate((12, 25), 1):
        if not retryable:
            break
        print(f"[summarizer] Temporary 503 spike on {retryable}; retrying in {wait_sec}s (attempt {attempt}/2)...")
        time.sleep(wait_sec)
        result, retryable = _try_models(retryable)
        if result is not None:
            return result

    raise RuntimeError(f"모든 Gemini 모델 호출에 실패했습니다. 마지막 오류: {last_error}")
