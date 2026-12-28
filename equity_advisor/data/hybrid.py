"""Hybrid adapter (default on your PC): one consistent source of fundamentals.

Why: Yahoo and Screener define some lines differently (bank revenue, operating
profit, free cash flow) and use different peer lists, so the same company could
score differently depending on the feed. Where this project ships a verbatim
Screener capture for a stock, its fundamentals, peers and segment notes come from
that capture, and only the market data (latest price and price history) comes
from Yahoo. Price-linked figures (P/E, market cap) are rescaled by the price
change, which keeps every ratio tied to the same reported profits.

Stocks without a capture use Yahoo throughout. The UI says which source fed what.
"""
from __future__ import annotations

from typing import Any, Dict

from ..schema import CompanyData, BenchmarkData, Provenance
from .base import DataAdapter, DataUnavailable
from .screener_capture import ScreenerCaptureAdapter
from .yahoo_adapter import YahooAdapter


class HybridAdapter(DataAdapter):
    name = "hybrid (Screener capture fundamentals + Yahoo prices)"

    def __init__(self, capture: ScreenerCaptureAdapter, yahoo: YahooAdapter):
        self.capture, self.yahoo = capture, yahoo
        self.captured = set(capture.available())

    def get_company(self, entry: Dict[str, Any]) -> CompanyData:
        sym = entry["symbol"]
        if sym not in self.captured:
            return self.yahoo.get_company(entry)
        c = self.capture.get_company(entry)
        try:
            raw = self.yahoo._fetch(sym + ".NS")
        except Exception as e:  # keep the capture's own prices
            c.warnings.append(f"Yahoo prices unavailable ({type(e).__name__}); using the capture's prices")
            return c
        closes = raw.get("closes") or []
        info = raw.get("info") or {}
        new_px = info.get("currentPrice") or info.get("regularMarketPrice") or (closes[-1][1] if closes else None)
        old_px = c.quote.price
        if not closes or not new_px or not old_px:
            c.warnings.append("Yahoo returned no usable prices; using the capture's prices")
            return c
        from .yahoo_adapter import analyst_from_info, events_from_info
        c.analyst = analyst_from_info(info, raw.get("fetched_at"))
        c.events = events_from_info(info)
        k = new_px / old_px
        q = c.quote
        q.price = new_px
        if q.pe_ttm is not None:
            q.pe_ttm = q.pe_ttm * k
        if q.market_cap_cr is not None:
            q.market_cap_cr = q.market_cap_cr * k
        if info.get("fiftyTwoWeekHigh"):
            q.high_52w = info["fiftyTwoWeekHigh"]
        if info.get("fiftyTwoWeekLow"):
            q.low_52w = info["fiftyTwoWeekLow"]
        q.as_of = raw.get("fetched_at", q.as_of)
        c.price_dates = [d for d, _ in closes]
        c.price_close = [v for _, v in closes]
        for p in c.peers:
            if p.is_self:
                p.pe = q.pe_ttm
                p.market_cap_cr = q.market_cap_cr
        if c.is_bfsi and entry.get("peers"):
            # banks: the capture's peer table has ROCE only; use the configured peers from Yahoo,
            # which carry ROE and P/B, so the table and its median come from one source
            ypeers = self.yahoo.peer_rows(entry, c.warnings)
            if ypeers:
                c.peers = [p for p in c.peers if p.is_self] + ypeers
        prov = Provenance(provider="yahoo-finance (yfinance, delayed/EOD)",
                          url=f"https://finance.yahoo.com/quote/{sym}.NS", fetched_at=raw.get("fetched_at", ""),
                          note=f"P/E and market cap rescaled from the Screener capture by the price change ({k:.3f}x)")
        c.provenance["quote"] = prov
        c.provenance["prices"] = prov
        return c

    def get_benchmark(self) -> BenchmarkData:
        try:
            return self.yahoo.get_benchmark()
        except Exception:
            return self.capture.get_benchmark()
