"""Commodities module (MCX-ready layout).

Free, official MCX data is not available through an API: MCX publishes daily
bhavcopy files on its website (no free API), and live MCX quotes come from
broker APIs (ICICIdirect Breeze, Choice FinX) or vendors (TrueData).
So this free module scores *global* futures from Yahoo (COMEX/NYMEX, in USD)
with an indicative INR conversion, using the same momentum rubric. Swap in
BreezeMCXAdapter below once you have a Breeze API key to score actual MCX contracts.
"""
from __future__ import annotations

from typing import Any, Dict, List

from ..engine.indicators import sma, rsi_wilder, close_on_or_before, months_back

COMMODITIES = [
    {"code": "GOLD", "name": "Gold (COMEX)", "yahoo": "GC=F", "mcx_equivalent": "MCX GOLD"},
    {"code": "SILVER", "name": "Silver (COMEX)", "yahoo": "SI=F", "mcx_equivalent": "MCX SILVER"},
    {"code": "CRUDE", "name": "WTI Crude (NYMEX)", "yahoo": "CL=F", "mcx_equivalent": "MCX CRUDEOIL"},
    {"code": "NATGAS", "name": "Natural Gas (NYMEX)", "yahoo": "NG=F", "mcx_equivalent": "MCX NATURALGAS"},
    {"code": "COPPER", "name": "Copper (COMEX)", "yahoo": "HG=F", "mcx_equivalent": "MCX COPPER"},
]


def momentum_card(dates: List[str], closes: List[float], bench_dates=None, bench_close=None) -> Dict[str, Any]:
    p = closes[-1] if closes else None
    d50, d200, rsi = sma(closes, 50), sma(closes, 200), rsi_wilder(closes)
    six = None
    if dates:
        a = close_on_or_before(dates, closes, months_back(dates[-1], 182))
        if a:
            six = (closes[-1] / a[1] - 1) * 100
    ma_pts = None
    if None not in (p, d50, d200):
        ma_pts = 6 if p > d50 > d200 else 3 if p > d200 else 0
    rsi_pts = None if rsi is None else 4 if 50 <= rsi <= 68 else 2 if (40 <= rsi < 50 or 68 < rsi <= 75) else 0
    trend_pts = None if six is None else 5 if six >= 10 else 3 if six >= 0 else 0
    parts = [x for x in (ma_pts, rsi_pts, trend_pts) if x is not None]
    maxes = [m for m, x in ((6, ma_pts), (4, rsi_pts), (5, trend_pts)) if x is not None]
    score = round(sum(parts) / sum(maxes) * 100, 1) if maxes else None
    return {"last": p, "dma50": d50, "dma200": d200, "rsi14": rsi, "return_6m_pct": six,
            "momentum_score_100": score,
            "note": "Momentum-only score (moving averages 6, 6M trend 5, RSI 4, scaled to 100). Commodities have no earnings, so no fundamental pillars."}


def score_commodities(yf_module=None) -> List[Dict[str, Any]]:
    if yf_module is None:
        import yfinance as yf_module
    fx = yf_module.Ticker("USDINR=X").history(period="5d")
    usdinr = float(fx["Close"].iloc[-1]) if fx is not None and not fx.empty else None
    out = []
    for c in COMMODITIES:
        h = yf_module.Ticker(c["yahoo"]).history(period="2y", interval="1d")
        if h is None or h.empty:
            out.append({**c, "status": "Data Unavailable"})
            continue
        d = [str(i)[:10] for i in h.index]
        cl = [float(v) for v in h["Close"]]
        card = momentum_card(d, cl)
        card.update({**c, "currency": "USD", "usdinr": usdinr,
                     "indicative_inr": cl[-1] * usdinr if usdinr else None,
                     "status": "ok", "as_of": d[-1],
                     "caveat": "Global futures price, not an MCX quote. MCX adds duty, premium and contract-size differences."})
        out.append(card)
    return out


class BreezeMCXAdapter:
    """Skeleton for ICICIdirect Breeze (free for ICICIdirect account holders).
    pip install breeze-connect; needs your own API key/secret and a daily session token.
    Rate limits: 100 calls/min, 5,000/day. Not wired by default."""

    def __init__(self, api_key: str, api_secret: str, session_token: str):
        from breeze_connect import BreezeConnect  # type: ignore
        self.b = BreezeConnect(api_key=api_key)
        self.b.generate_session(api_secret=api_secret, session_token=session_token)

    def daily_closes(self, stock_code: str, expiry_date: str, from_iso: str, to_iso: str):
        r = self.b.get_historical_data_v2(interval="1day", from_date=f"{from_iso}T07:00:00.000Z",
                                          to_date=f"{to_iso}T07:00:00.000Z", stock_code=stock_code,
                                          exchange_code="MCX", product_type="futures", expiry_date=expiry_date)
        rows = r.get("Success") or []
        return [row["datetime"][:10] for row in rows], [float(row["close"]) for row in rows]
