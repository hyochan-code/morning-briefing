"""News RSS/Atom feed configuration for the Morning Macro & Blockchain Briefing.

Categories:
- macro: Global & Korean macroeconomics (Fed, rates, CPI, FX, equities, trade, Korea economy)
- bigtech_calendar: Big Tech / AI movers + today's economic calendar & earnings
- regulation_rwa: Blockchain institutional adoption, regulation, STO, RWA, stablecoins
- tech_dev: Blockchain engineering, protocol upgrades, L2, ZK, PQC, security (DeFi-light)
- buzz: Crypto breaking/community buzz (Wu Blockchain, X-originated breaking news, Reddit)
"""

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class FeedSource:
    name: str
    category: str
    lang: str  # "ko" or "en"
    url: str
    max_items: int = 12


FEEDS: List[FeedSource] = [
    # 1. 거시경제 전체 (미국/글로벌 + 한국)
    FeedSource(
        name="Yahoo Finance (via Google News)",
        category="macro",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=site:finance.yahoo.com+when:1d&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=14,
    ),
    FeedSource(
        name="CNBC Top News",
        category="macro",
        lang="en",
        url="https://www.cnbc.com/id/100003114/device/rss/rss.html",
        max_items=10,
    ),
    FeedSource(
        name="CNBC Economy",
        category="macro",
        lang="en",
        url="https://www.cnbc.com/id/20910258/device/rss/rss.html",
        max_items=10,
    ),
    FeedSource(
        name="Google News Global · Macro",
        category="macro",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(Federal+Reserve+OR+inflation+OR+CPI+OR+Treasury+yield+OR+tariffs+OR+"
            "GDP+OR+jobs+report+OR+oil+price+OR+Wall+Street+stocks)+when:1d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=14,
    ),
    FeedSource(
        name="Google News KR · 거시경제",
        category="macro",
        lang="ko",
        url=(
            "https://news.google.com/rss/search?"
            "q=(%EA%B8%88%EB%A6%AC+OR+%EC%97%B0%EC%A4%80+OR+%ED%99%98%EC%9C%A8+OR+"
            "%EB%AC%BC%EA%B0%80+OR+%EC%BD%94%EC%8A%A4%ED%94%BC+OR+%EB%82%98%EC%8A%A4%EB%8B%A5+OR+"
            "%EA%B4%80%EC%84%B8+OR+%ED%95%9C%EA%B5%AD%EC%9D%80%ED%96%89)+when:1d"
            "&hl=ko&gl=KR&ceid=KR:ko"
        ),
        max_items=14,
    ),
    FeedSource(
        name="Google News KR · 경제 헤드라인",
        category="macro",
        lang="ko",
        url="https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=ko&gl=KR&ceid=KR:ko",
        max_items=10,
    ),
    # 2. 빅테크·AI 종목 뉴스 & 주요 경제지표/실적 일정
    FeedSource(
        name="Google News Global · Big Tech & AI",
        category="bigtech_calendar",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(Nvidia+OR+Microsoft+OR+Apple+OR+Alphabet+OR+Amazon+OR+Meta+OR+Tesla)+"
            "(stock+OR+earnings+OR+AI+OR+shares)+when:1d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=12,
    ),
    FeedSource(
        name="Google News Global · US Economic Calendar & Earnings",
        category="bigtech_calendar",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(economic+calendar+OR+earnings+this+week+OR+CPI+release+OR+FOMC+OR+PCE+report)+when:1d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=8,
    ),
    # 3. 블록체인 제도권 · 규제 · STO · RWA · 스테이블코인
    FeedSource(
        name="Google News KR · 규제/STO/RWA",
        category="regulation_rwa",
        lang="ko",
        url=(
            "https://news.google.com/rss/search?"
            "q=(%ED%86%A0%ED%81%B0%EC%A6%9D%EA%B6%8C+OR+STO+OR+RWA+OR+"
            "%EC%8A%A4%ED%85%8C%EC%9D%B4%EB%B8%94%EC%BD%94%EC%9D%B8+OR+"
            "%EA%B0%80%EC%83%81%EC%9E%90%EC%82%B0+%EA%B7%9C%EC%A0%9C+OR+"
            "%EA%B8%88%EC%9C%B5%EC%9C%84+%EB%B8%94%EB%A1%9D%EC%B2%B4%EC%9D%B8)+when:2d"
            "&hl=ko&gl=KR&ceid=KR:ko"
        ),
        max_items=12,
    ),
    FeedSource(
        name="Google News Global · Regulation/RWA/Stablecoin",
        category="regulation_rwa",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(stablecoin+OR+RWA+OR+tokenization+OR+SEC+crypto+OR+"
            "crypto+regulation+OR+CBDC+OR+Bitcoin+ETF)+when:1d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=12,
    ),
    FeedSource(
        name="CoinDesk (via Google News)",
        category="regulation_rwa",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=site:coindesk.com+when:1d&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=12,
    ),
    FeedSource(
        name="The Block",
        category="regulation_rwa",
        lang="en",
        url="https://www.theblock.co/rss.xml",
        max_items=12,
    ),
    # 4. 블록체인 기술 · 개발 · 보안 이슈 (DeFi 초보자 눈높이)
    FeedSource(
        name="Google News KR · 블록체인 기술/개발",
        category="tech_dev",
        lang="ko",
        url=(
            "https://news.google.com/rss/search?"
            "q=(%EB%B8%94%EB%A1%9D%EC%B2%B4%EC%9D%B8+%EA%B8%B0%EC%88%A0+OR+"
            "%EC%9D%B4%EB%8D%94%EB%A6%AC%EC%9B%80+%EC%97%85%EA%B7%B8%EB%A0%88%EC%9D%B4%EB%93%9C+OR+"
            "%EB%A0%88%EC%9D%B4%EC%96%B42+OR+%EC%98%81%EC%A7%80%EC%8B%9D%EC%A6%9D%EB%AA%85+OR+"
            "%EC%96%91%EC%9E%90%EB%82%B4%EC%84%B1+%EB%B8%94%EB%A1%9D%EC%B2%B4%EC%9D%B8+OR+"
            "%EB%B8%94%EB%A1%9D%EC%B2%B4%EC%9D%B8+%EB%B3%B4%EC%95%88)+when:2d"
            "&hl=ko&gl=KR&ceid=KR:ko"
        ),
        max_items=10,
    ),
    FeedSource(
        name="Google News Global · Blockchain Tech/Dev",
        category="tech_dev",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(Ethereum+upgrade+OR+Layer+2+OR+zero-knowledge+OR+"
            "mainnet+launch+OR+blockchain+security+OR+post-quantum+blockchain+OR+"
            "Solana+upgrade+OR+wallet+infrastructure)+when:1d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=12,
    ),
    FeedSource(
        name="Decrypt",
        category="tech_dev",
        lang="en",
        url="https://decrypt.co/feed",
        max_items=10,
    ),
    FeedSource(
        name="Cointelegraph",
        category="tech_dev",
        lang="en",
        url="https://cointelegraph.com/rss",
        max_items=10,
    ),
    # 5. 해외 속보 · X / 커뮤니티 화제 (Grok 무료 대체 소스)
    FeedSource(
        name="DL News (via Google News)",
        category="buzz",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(site:dlnews.com+OR+\"Wu+Blockchain\"+OR+site:cryptoslate.com)+when:2d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=10,
    ),
    FeedSource(
        name="Google News Global · Crypto X/Breaking Buzz",
        category="buzz",
        lang="en",
        url=(
            "https://news.google.com/rss/search?"
            "q=(crypto+OR+blockchain+OR+Ethereum+OR+Bitcoin)+"
            "(hack+OR+exploit+OR+Vitalik+OR+viral+OR+whale+OR+outage)+when:1d"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
        max_items=10,
    ),
    FeedSource(
        name="Google News KR · 크립토 속보/화제",
        category="buzz",
        lang="ko",
        url=(
            "https://news.google.com/rss/search?"
            "q=(%EB%B8%94%EB%A1%9D%EB%AF%B8%EB%94%94%EC%96%B4+OR+%ED%86%A0%ED%81%B0%ED%8F%AC%EC%8A%A4%ED%8A%B8+OR+%EC%BD%94%EC%9D%B8%EB%8B%88%EC%8A%A4)+when:1d"
            "&hl=ko&gl=KR&ceid=KR:ko"
        ),
        max_items=10,
    ),
]
