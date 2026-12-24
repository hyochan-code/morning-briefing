"""Verified market data fetcher using Yahoo Finance chart endpoint (no guessing).

Fetches previous US close & daily % change for:
- US Indices: S&P 500, NASDAQ, Dow Jones
- Macro & Crypto: US 10Y Yield, Dollar Index, USD/KRW, WTI Crude, Bitcoin, Ethereum
- Big Tech / AI: NVDA, MSFT, AAPL, GOOGL, AMZN, META, TSLA

Any ticker that cannot be fetched cleanly returns available=False ("확인 불가").
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests


KST = timezone(timedelta(hours=9))
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}
TIMEOUT_SECONDS = 12


@dataclass(frozen=True)
class TickerSpec:
    group: str  # "indices", "macro_crypto", "bigtech"
    symbol: str
    label: str
    unit: str = ""
    decimals: int = 2


TICKERS: List[TickerSpec] = [
    # US Equities
    TickerSpec("indices", "^GSPC", "S&P 500", "", 2),
    TickerSpec("indices", "^IXIC", "나스닥", "", 2),
    TickerSpec("indices", "^DJI", "다우존스", "", 2),
    # Rates, FX, Oil, Crypto
    TickerSpec("macro_crypto", "^TNX", "미 10년물 국채금리", "%", 3),
    TickerSpec("macro_crypto", "DX-Y.NYB", "달러인덱스 (DXY)", "", 2),
    TickerSpec("macro_crypto", "KRW=X", "원/달러 환율", "원", 1),
    TickerSpec("macro_crypto", "CL=F", "WTI 국제유가", "$", 2),
    TickerSpec("macro_crypto", "BTC-USD", "비트코인 (BTC)", "$", 0),
    TickerSpec("macro_crypto", "ETH-USD", "이더리움 (ETH)", "$", 0),
    # Big Tech / AI
    TickerSpec("bigtech", "NVDA", "엔비디아 (NVDA)", "$", 2),
    TickerSpec("bigtech", "MSFT", "마이크로소프트 (MSFT)", "$", 2),
    TickerSpec("bigtech", "AAPL", "애플 (AAPL)", "$", 2),
    TickerSpec("bigtech", "GOOGL", "알파벳 (GOOGL)", "$", 2),
    TickerSpec("bigtech", "AMZN", "아마존 (AMZN)", "$", 2),
    TickerSpec("bigtech", "META", "메타 (META)", "$", 2),
    TickerSpec("bigtech", "TSLA", "테슬라 (TSLA)", "$", 2),
]


@dataclass
class Quote:
    group: str
    symbol: str
    label: str
    available: bool
    price: Optional[float]
    change: Optional[float]
    change_pct: Optional[float]
    price_display: str
    change_display: str
    direction: str  # "up", "down", "flat", "na"
    as_of: str = ""


def _format_price(val: float, unit: str, decimals: int) -> str:
    num = f"{val:,.{decimals}f}"
    if unit == "$":
        return f"${num}"
    if unit:
        return f"{num}{unit}"
    return num


def _fetch_single_quote(spec: TickerSpec) -> Tuple[Quote, Optional[str]]:
    url = YAHOO_CHART_URL.format(symbol=requests.utils.quote(spec.symbol, safe=""))
    params = {"interval": "1d", "range": "5d"}
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        payload = resp.json()
        result = (payload.get("chart") or {}).get("result")
        if not result:
            raise ValueError("empty chart result")
        entry = result[0]
        meta = entry.get("meta") or {}

        # Extract last two valid daily closes for reliable change calculation
        quote_series = ((entry.get("indicators") or {}).get("quote") or [{}])[0]
        closes = [c for c in (quote_series.get("close") or []) if c is not None]

        price = meta.get("regularMarketPrice")
        if price is None and closes:
            price = closes[-1]

        prev_close = meta.get("chartPreviousClose")
        if len(closes) >= 2:
            # Prefer adjacent trading-day close when 5d series is available
            prev_close = closes[-2]
            if price is None:
                price = closes[-1]
        if prev_close is None:
            prev_close = meta.get("previousClose")

        if price is None:
            raise ValueError("missing price")

        change: Optional[float] = None
        change_pct: Optional[float] = None
        direction = "flat"
        change_display = "변동 확인 불가"

        if prev_close and prev_close != 0:
            change = float(price) - float(prev_close)
            change_pct = (change / float(prev_close)) * 100.0
            sign = "+" if change > 0 else ""
            if change > 0.0001:
                direction = "up"
            elif change < -0.0001:
                direction = "down"
            else:
                direction = "flat"
            if spec.unit == "%":
                # Treasury yield is shown in percentage points (bp/p)
                change_display = f"{sign}{change:.3f}%p ({sign}{change_pct:.2f}%)"
            else:
                change_display = f"{sign}{change_pct:.2f}%"

        ts_epoch = meta.get("regularMarketTime")
        as_of = ""
        if ts_epoch:
            as_of = datetime.fromtimestamp(ts_epoch, tz=KST).strftime("%m/%d %H:%M KST")

        return (
            Quote(
                group=spec.group,
                symbol=spec.symbol,
                label=spec.label,
                available=True,
                price=round(float(price), 4),
                change=round(change, 4) if change is not None else None,
                change_pct=round(change_pct, 2) if change_pct is not None else None,
                price_display=_format_price(float(price), spec.unit, spec.decimals),
                change_display=change_display,
                direction=direction,
                as_of=as_of,
            ),
            None,
        )
    except Exception as exc:
        return (
            Quote(
                group=spec.group,
                symbol=spec.symbol,
                label=spec.label,
                available=False,
                price=None,
                change=None,
                change_pct=None,
                price_display="확인 불가",
                change_display="확인 불가",
                direction="na",
            ),
            f"[{spec.symbol}] {exc}",
        )


def fetch_market_snapshot() -> Dict[str, Any]:
    """Fetch all verified market quotes concurrently and group them in display order."""
    quotes_by_symbol: Dict[str, Quote] = {}
    errors: List[str] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_fetch_single_quote, spec): spec for spec in TICKERS}
        for fut in as_completed(futures):
            quote, err = fut.result()
            quotes_by_symbol[quote.symbol] = quote
            if err:
                errors.append(err)

    grouped: Dict[str, List[Dict[str, Any]]] = {
        "indices": [],
        "macro_crypto": [],
        "bigtech": [],
    }
    available_count = 0
    for spec in TICKERS:
        q = quotes_by_symbol[spec.symbol]
        if q.available:
            available_count += 1
        grouped[spec.group].append(asdict(q))

    return {
        "fetched_at_kst": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "yahoo_accessible": available_count > 0,
        "available_count": available_count,
        "total_count": len(TICKERS),
        "groups": grouped,
        "errors": errors,
    }
