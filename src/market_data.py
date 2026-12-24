"""Verified market data fetcher with batch yfinance + Stooq/CoinGecko/ER-API fallbacks.

Fetches previous US close & daily % change for:
- US Indices: S&P 500, NASDAQ, Dow Jones
- Macro & Crypto: US 10Y Yield, Dollar Index, USD/KRW, WTI Crude, Bitcoin, Ethereum
- Big Tech / AI: NVDA, MSFT, AAPL, GOOGL, AMZN, META, TSLA

Never fabricates numbers: any ticker unavailable across all verified sources
returns available=False ("확인 불가").
"""

import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import io
import time
from typing import Any, Dict, List, Optional, Tuple

import requests
import yfinance as yf


KST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
}
TIMEOUT_SECONDS = 12


@dataclass(frozen=True)
class TickerSpec:
    group: str  # "indices", "macro_crypto", "bigtech"
    symbol: str  # Yahoo Finance symbol
    label: str
    unit: str = ""
    decimals: int = 2
    stooq_symbol: str = ""  # Verified fallback on stooq.com
    coingecko_id: str = ""  # Verified fallback on CoinGecko


TICKERS: List[TickerSpec] = [
    # US Equities
    TickerSpec("indices", "^GSPC", "S&P 500", "", 2, stooq_symbol="^spx"),
    TickerSpec("indices", "^IXIC", "나스닥", "", 2, stooq_symbol="^ndq"),
    TickerSpec("indices", "^DJI", "다우존스", "", 2, stooq_symbol="^dji"),
    # Rates, FX, Oil, Crypto
    TickerSpec("macro_crypto", "^TNX", "미 10년물 국채금리", "%", 3, stooq_symbol="10usy.b"),
    TickerSpec("macro_crypto", "DX-Y.NYB", "달러인덱스 (DXY)", "", 2, stooq_symbol="dx.f"),
    TickerSpec("macro_crypto", "KRW=X", "원/달러 환율", "원", 1, stooq_symbol="usdkrw"),
    TickerSpec("macro_crypto", "CL=F", "WTI 국제유가", "$", 2, stooq_symbol="cl.f"),
    TickerSpec("macro_crypto", "BTC-USD", "비트코인 (BTC)", "$", 0, coingecko_id="bitcoin"),
    TickerSpec("macro_crypto", "ETH-USD", "이더리움 (ETH)", "$", 0, coingecko_id="ethereum"),
    # Big Tech / AI
    TickerSpec("bigtech", "NVDA", "엔비디아 (NVDA)", "$", 2, stooq_symbol="nvda.us"),
    TickerSpec("bigtech", "MSFT", "마이크로소프트 (MSFT)", "$", 2, stooq_symbol="msft.us"),
    TickerSpec("bigtech", "AAPL", "애플 (AAPL)", "$", 2, stooq_symbol="aapl.us"),
    TickerSpec("bigtech", "GOOGL", "알파벳 (GOOGL)", "$", 2, stooq_symbol="googl.us"),
    TickerSpec("bigtech", "AMZN", "아마존 (AMZN)", "$", 2, stooq_symbol="amzn.us"),
    TickerSpec("bigtech", "META", "메타 (META)", "$", 2, stooq_symbol="meta.us"),
    TickerSpec("bigtech", "TSLA", "테슬라 (TSLA)", "$", 2, stooq_symbol="tsla.us"),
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
    provider: str = ""


def _format_price(val: float, unit: str, decimals: int) -> str:
    num = f"{val:,.{decimals}f}"
    if unit == "$":
        return f"${num}"
    if unit:
        return f"{num}{unit}"
    return num


def _make_quote(
    spec: TickerSpec,
    price: float,
    prev_close: Optional[float],
    change_pct_override: Optional[float] = None,
    provider: str = "Yahoo Finance",
) -> Quote:
    change: Optional[float] = None
    change_pct: Optional[float] = None
    direction = "flat"
    change_display = "변동 확인 불가"

    if change_pct_override is not None:
        change_pct = float(change_pct_override)
        sign = "+" if change_pct > 0 else ""
        if change_pct > 0.005:
            direction = "up"
        elif change_pct < -0.005:
            direction = "down"
        change_display = f"{sign}{change_pct:.2f}%"
    elif prev_close is not None and prev_close != 0:
        change = float(price) - float(prev_close)
        change_pct = (change / float(prev_close)) * 100.0
        sign = "+" if change > 0 else ""
        if change > 0.0001:
            direction = "up"
        elif change < -0.0001:
            direction = "down"
        if spec.unit == "%":
            change_display = f"{sign}{change:.3f}%p ({sign}{change_pct:.2f}%)"
        else:
            change_display = f"{sign}{change_pct:.2f}%"

    return Quote(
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
        provider=provider,
    )


def _na_quote(spec: TickerSpec) -> Quote:
    return Quote(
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
        provider="",
    )


def _fetch_via_yfinance_batch() -> Tuple[Dict[str, Quote], List[str]]:
    """Fetch all tickers in a single polite yfinance batch to avoid HTTP 429 bursts."""
    quotes: Dict[str, Quote] = {}
    errors: List[str] = []
    symbols = [t.symbol for t in TICKERS]

    try:
        df = yf.download(
            tickers=symbols,
            period="7d",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            threads=False,
            progress=False,
        )
    except Exception as exc:
        return quotes, [f"[yfinance batch] {exc}"]

    if df is None or df.empty:
        return quotes, ["[yfinance batch] empty dataframe"]

    for spec in TICKERS:
        try:
            if len(symbols) == 1:
                sub = df
            elif spec.symbol in df.columns.get_level_values(0):
                sub = df[spec.symbol]
            else:
                continue

            closes = sub["Close"].dropna()
            if len(closes) == 0:
                continue
            price = float(closes.iloc[-1])
            prev_close = float(closes.iloc[-2]) if len(closes) >= 2 else None
            quotes[spec.symbol] = _make_quote(spec, price, prev_close, provider="Yahoo Finance")
        except Exception as exc:
            errors.append(f"[yfinance:{spec.symbol}] {exc}")

    return quotes, errors


def _fetch_coingecko_fallback(missing_specs: List[TickerSpec]) -> Tuple[Dict[str, Quote], List[str]]:
    """Fetch BTC/ETH from CoinGecko free public API if Yahoo missed them."""
    targets = [s for s in missing_specs if s.coingecko_id]
    if not targets:
        return {}, []
    ids = ",".join(s.coingecko_id for s in targets)
    url = "https://api.coingecko.com/api/v3/simple/price"
    params = {"ids": ids, "vs_currencies": "usd", "include_24hr_change": "true"}
    quotes: Dict[str, Quote] = {}
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        data = resp.json()
        for spec in targets:
            row = data.get(spec.coingecko_id) or {}
            usd = row.get("usd")
            chg = row.get("usd_24h_change")
            if usd is not None:
                quotes[spec.symbol] = _make_quote(
                    spec, float(usd), None, change_pct_override=chg, provider="CoinGecko"
                )
        return quotes, []
    except Exception as exc:
        return {}, [f"[coingecko] {exc}"]


def _fetch_stooq_fallback(missing_specs: List[TickerSpec]) -> Tuple[Dict[str, Quote], List[str]]:
    """Fetch missing indices/rates/FX/oil/stocks from Stooq daily CSV."""
    quotes: Dict[str, Quote] = {}
    errors: List[str] = []
    targets = [s for s in missing_specs if s.stooq_symbol]

    for spec in targets:
        url = f"https://stooq.com/q/d/l/?s={spec.stooq_symbol}&i=d"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT_SECONDS)
            resp.raise_for_status()
            text = resp.text.strip()
            if not text or "No data" in text:
                raise ValueError("no data from stooq")
            rows = list(csv.DictReader(io.StringIO(text)))
            closes = [float(r["Close"]) for r in rows if r.get("Close") and r["Close"] != "N/A"]
            if not closes:
                raise ValueError("empty close series")
            price = closes[-1]
            prev_close = closes[-2] if len(closes) >= 2 else None
            quotes[spec.symbol] = _make_quote(spec, price, prev_close, provider="Stooq")
        except Exception as exc:
            errors.append(f"[stooq:{spec.symbol}] {exc}")
        time.sleep(0.15)

    return quotes, errors


def _fetch_krw_fallback(missing_specs: List[TickerSpec]) -> Tuple[Dict[str, Quote], List[str]]:
    """Last-resort USD/KRW spot rate via open.er-api.com (no change % available)."""
    krw_spec = next((s for s in missing_specs if s.symbol == "KRW=X"), None)
    if not krw_spec:
        return {}, []
    try:
        resp = requests.get("https://open.er-api.com/v6/latest/USD", headers=HEADERS, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        rate = (resp.json().get("rates") or {}).get("KRW")
        if rate is None:
            raise ValueError("KRW rate missing")
        return {
            krw_spec.symbol: _make_quote(krw_spec, float(rate), None, provider="ExchangeRate-API")
        }, []
    except Exception as exc:
        return {}, [f"[er-api:KRW=X] {exc}"]


def fetch_market_snapshot() -> Dict[str, Any]:
    """Fetch verified market quotes via Yahoo Finance batch with automatic free fallbacks."""
    quotes_by_symbol, errors = _fetch_via_yfinance_batch()
    yahoo_count = len(quotes_by_symbol)

    missing = [t for t in TICKERS if t.symbol not in quotes_by_symbol]
    if missing:
        cg_quotes, cg_errs = _fetch_coingecko_fallback(missing)
        quotes_by_symbol.update(cg_quotes)
        errors.extend(cg_errs)

    missing = [t for t in TICKERS if t.symbol not in quotes_by_symbol]
    if missing:
        stooq_quotes, stooq_errs = _fetch_stooq_fallback(missing)
        quotes_by_symbol.update(stooq_quotes)
        errors.extend(stooq_errs)

    missing = [t for t in TICKERS if t.symbol not in quotes_by_symbol]
    if missing:
        krw_quotes, krw_errs = _fetch_krw_fallback(missing)
        quotes_by_symbol.update(krw_quotes)
        errors.extend(krw_errs)

    grouped: Dict[str, List[Dict[str, Any]]] = {
        "indices": [],
        "macro_crypto": [],
        "bigtech": [],
    }
    available_count = 0
    providers_used = set()
    for spec in TICKERS:
        q = quotes_by_symbol.get(spec.symbol) or _na_quote(spec)
        if q.available:
            available_count += 1
            if q.provider:
                providers_used.add(q.provider)
        grouped[spec.group].append(asdict(q))

    used_fallback = any(p != "Yahoo Finance" for p in providers_used)
    return {
        "fetched_at_kst": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "yahoo_accessible": yahoo_count >= len(TICKERS) // 2,
        "used_fallback_sources": used_fallback,
        "providers_used": sorted(providers_used),
        "available_count": available_count,
        "total_count": len(TICKERS),
        "groups": grouped,
        "errors": errors,
    }
