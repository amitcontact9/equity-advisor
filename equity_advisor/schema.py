"""Canonical data model shared by every adapter, agent and the UI.

All money values are in Rs crore (Cr) unless the field name says otherwise.
Every adapter must fill `provenance` so the verifier can trace each number
back to the raw response it came from. Missing values stay None: no adapter
may invent a number.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any

Num = Optional[float]


@dataclass
class Provenance:
    provider: str            # e.g. "yahoo-finance (yfinance)" or "screener.in public page"
    url: str
    fetched_at: str          # ISO-8601 UTC
    note: str = ""


@dataclass
class Quote:
    price: Num = None
    market_cap_cr: Num = None
    pe_ttm: Num = None
    high_52w: Num = None
    low_52w: Num = None
    book_value: Num = None   # per share, Rs
    as_of: str = ""


@dataclass
class Annual:
    """Fiscal-year series, oldest -> newest, all lists aligned with `years`."""
    years: List[str] = field(default_factory=list)
    sales: List[Num] = field(default_factory=list)
    operating_profit: List[Num] = field(default_factory=list)   # EBITDA-like (before D&A, interest, other income)
    interest: List[Num] = field(default_factory=list)
    depreciation: List[Num] = field(default_factory=list)
    pbt: List[Num] = field(default_factory=list)
    net_profit: List[Num] = field(default_factory=list)
    eps: List[Num] = field(default_factory=list)
    equity: List[Num] = field(default_factory=list)            # share capital + reserves
    borrowings: List[Num] = field(default_factory=list)
    total_assets: List[Num] = field(default_factory=list)
    fixed_assets: List[Num] = field(default_factory=list)
    cwip: List[Num] = field(default_factory=list)
    cfo: List[Num] = field(default_factory=list)
    fcf: List[Num] = field(default_factory=list)


@dataclass
class Peer:
    name: str
    pe: Num = None
    market_cap_cr: Num = None
    np_qtr_cr: Num = None
    sales_qtr_cr: Num = None
    roce_pct: Num = None
    roe_pct: Num = None      # return on equity (shown instead of ROCE for banks/NBFCs)
    pb: Num = None           # price / book value
    is_self: bool = False


@dataclass
class CompanyData:
    symbol: str                       # NSE symbol, e.g. "TCS"
    yahoo_ticker: str                 # e.g. "TCS.NS"
    name: str
    sector: str
    tier: str                         # "Blue-chip" | "Mid-cap" | "Rising Star"
    themes: List[str] = field(default_factory=list)
    is_bfsi: bool = False
    about: str = ""
    quote: Quote = field(default_factory=Quote)
    annual: Annual = field(default_factory=Annual)
    ttm_sales: Num = None
    ttm_net_profit: Num = None
    qtr_sales: Num = None             # latest quarter, own row of peer table
    qtr_net_profit: Num = None
    promoter_quarters: List[str] = field(default_factory=list)
    promoter_pct: List[Num] = field(default_factory=list)
    pledge_pct: Num = None            # not in free feeds -> None
    gnpa_pct: Num = None              # banks
    rnd_pct_sales: Num = None         # documented R&D intensity when the source discloses it
    car_pct: Num = None               # banks: capital adequacy ratio when the source discloses it
    utility: bool = False             # Power/Utility: judge debt on serviceability, not plain D/E
    conglomerate: bool = False        # multi-business group: score valuation against its own history
    own_pe_median_5y: Num = None      # median of the company's own PE over ~5 years
    analyst: Dict[str, Any] = field(default_factory=dict)   # outside analysts' targets, shown beside ours, never scored
    events: Dict[str, Any] = field(default_factory=dict)    # next results date, ex-dividend date, dividend yield
    own_pe_median_note: str = ""      # where that median came from
    segments: List[Dict[str, str]] = field(default_factory=list)   # [{"name","detail"}] sourced lines only
    segment_note: str = ""            # e.g. what the free feed does not show
    segment_source: str = ""
    peers: List[Peer] = field(default_factory=list)
    peer_median_pe: Num = None
    peer_median_note: str = ""
    price_dates: List[str] = field(default_factory=list)
    price_close: List[float] = field(default_factory=list)
    provenance: Dict[str, Provenance] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BenchmarkData:
    name: str
    dates: List[str]
    close: List[float]
    provenance: Provenance
