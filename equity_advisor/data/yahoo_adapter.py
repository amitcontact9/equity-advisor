"""Default adapter for your own PC: free, delayed/EOD data via yfinance.

Units: Yahoo reports rupees; everything is converted to Rs crore (/1e7).
Definitions differ a little from Screener (e.g. EBITDA is Yahoo's line), and
the UI says which provider each number came from.
Yahoo gives about 4 annual years, which is exactly what 3-year CAGRs need.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from statistics import median
from typing import Any, Dict, List, Optional

from ..engine.indicators import close_on_or_before
from ..schema import CompanyData, BenchmarkData, Quote, Annual, Peer, Provenance
from .base import DataAdapter, DataUnavailable
from .cache import Cache

CR = 1e7
PRICE_TTL = 12 * 3600          # EOD prices: refresh twice a day at most
FUND_TTL = 7 * 24 * 3600       # statements: weekly


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row(df, *names) -> Optional[Dict[str, float]]:
    """Return {column_date_iso: value} for the first matching row name."""
    if df is None or getattr(df, "empty", True):
        return None
    for n in names:
        if n in df.index:
            s = df.loc[n]
            out = {}
            for col, v in s.items():
                try:
                    fv = float(v)
                except (TypeError, ValueError):
                    continue
                if fv == fv:  # not NaN
                    out[str(col)[:10]] = fv
            return out
    return None


def _fy_label(iso: str) -> str:
    y, m = int(iso[:4]), int(iso[5:7])
    return datetime(y, m, 1).strftime("%b %Y")


def events_from_info(info: Dict[str, Any]) -> Dict[str, Any]:
    """Coming dates and the dividend yield, when Yahoo gives them."""
    def day(ts):
        try:
            return datetime.fromtimestamp(int(ts), timezone.utc).date().isoformat() if ts else None
        except Exception:
            return None
    dy = info.get("dividendYield")
    out = {"next_results": day(info.get("earningsTimestampStart") or info.get("earningsTimestamp")),
           "ex_dividend": day(info.get("exDividendDate")),
           "dividend_yield_pct": (dy if dy and dy > 1 else dy * 100) if isinstance(dy, (int, float)) else None}
    return {k: v for k, v in out.items() if v is not None}


def analyst_from_info(info: Dict[str, Any], fetched_at: Optional[str]) -> Dict[str, Any]:
    """Outside analysts' 12-month price targets as Yahoo reports them. Shown for comparison only."""
    n = info.get("numberOfAnalystOpinions")
    if not info.get("targetMeanPrice") or not n:
        return {}
    return {"mean": info.get("targetMeanPrice"), "low": info.get("targetLowPrice"), "high": info.get("targetHighPrice"),
            "analysts": n, "consensus": (info.get("recommendationKey") or "").replace("_", " ") or None,
            "source": "Yahoo Finance analyst consensus (12-month targets)", "fetched_at": fetched_at}


class YahooAdapter(DataAdapter):
    name = "yahoo"

    def __init__(self, cache: Optional[Cache] = None, pause_s: float = 0.4, yf_module=None):
        if yf_module is None:
            import yfinance as yf_module  # imported lazily so tests can inject a fake
        self.yf = yf_module
        self.cache = cache or Cache()
        self.pause_s = pause_s
        self.force = False  # True bypasses the cache (the app's Refresh button)

    # ------------------------------------------------------------ raw fetch
    def _fetch(self, ticker: str) -> Dict[str, Any]:
        key = f"yahoo:{ticker}"
        hit = None if self.force else self.cache.get(key, PRICE_TTL)
        if hit:
            return hit
        t = self.yf.Ticker(ticker)
        try:
            info = dict(t.info or {})
        except Exception:
            info = {}
        rows = {}
        for attr, names in {
            "income": ("income_stmt", {
                "sales": ("Total Revenue", "Operating Revenue"),
                "ebitda": ("EBITDA", "Normalized EBITDA"),
                "op_income": ("Operating Income", "Total Operating Income As Reported"),
                "int_income": ("Interest Income",),
                "interest": ("Interest Expense", "Interest Expense Non Operating"),
                "depreciation": ("Reconciled Depreciation", "Depreciation And Amortization"),
                "pbt": ("Pretax Income",),
                "net_profit": ("Net Income Common Stockholders", "Net Income"),
                "eps": ("Diluted EPS", "Basic EPS"),
                "rnd": ("Research And Development",)}),
            "balance": ("balance_sheet", {
                "equity": ("Stockholders Equity", "Common Stock Equity"),
                "borrowings": ("Total Debt",),
                "total_assets": ("Total Assets",),
                "fixed_assets": ("Net PPE",),
                "cwip": ("Construction In Progress",)}),
            "cash": ("cashflow", {
                "cfo": ("Operating Cash Flow",),
                "fcf": ("Free Cash Flow",)}),
            "q_income": ("quarterly_income_stmt", {
                "sales": ("Total Revenue", "Operating Revenue"),
                "net_profit": ("Net Income Common Stockholders", "Net Income")}),
        }.items():
            df = getattr(t, names[0], None)
            rows[attr] = {k: _row(df, *v) for k, v in names[1].items()}
        hist = t.history(period="5y", interval="1d", auto_adjust=False)
        closes = []
        if hist is not None and not hist.empty:
            closes = [[str(i)[:10], float(v)] for i, v in hist["Close"].items() if v == v]
        raw = {"info": {k: info.get(k) for k in (
            "longName", "currentPrice", "regularMarketPrice", "marketCap", "trailingPE", "fiftyTwoWeekHigh",
            "fiftyTwoWeekLow", "bookValue", "longBusinessSummary", "heldPercentInsiders", "sharesOutstanding",
            "returnOnEquity", "priceToBook", "targetMeanPrice", "targetLowPrice", "targetHighPrice",
            "numberOfAnalystOpinions", "recommendationKey", "dividendYield", "exDividendDate",
            "earningsTimestamp", "earningsTimestampStart")},
            "rows": rows, "closes": closes, "fetched_at": _now()}
        self.cache.put(key, raw)
        time.sleep(self.pause_s)
        return raw

    # ------------------------------------------------------------ mapping
    def _company_from_raw(self, entry: Dict[str, Any], raw: Dict[str, Any], ticker: str) -> CompanyData:
        info, rows = raw["info"], raw["rows"]
        inc, bal, cash, qi = rows["income"], rows["balance"], rows["cash"], rows["q_income"]
        if not inc.get("sales"):
            raise DataUnavailable(f"Yahoo returned no income statement for {ticker}")
        dates = sorted(inc["sales"].keys())[-5:]

        def series(d, k, scale=CR):
            m = d.get(k) or {}
            return [m[x] / scale if x in m else None for x in dates]

        bfsi = bool(entry.get("bfsi"))
        # Match Screener's definitions so the same stock scores alike from either source:
        # operating profit = operating income + depreciation (other income excluded; Yahoo's EBITDA
        # includes it), and a bank's revenue = gross interest income (Yahoo's Total Revenue is net).
        ebitda = series(inc, "ebitda")
        opi, dep = series(inc, "op_income"), series(inc, "depreciation")
        op_profit = [o + d if o is not None and d is not None else e for o, d, e in zip(opi, dep, ebitda)]
        sales = series(inc, "sales")
        if bfsi and inc.get("int_income"):
            gross = series(inc, "int_income")
            sales = [g if g is not None else t for g, t in zip(gross, sales)]
        annual = Annual(
            years=[_fy_label(x) for x in dates], sales=sales, operating_profit=op_profit,
            interest=series(inc, "interest"), depreciation=series(inc, "depreciation"), pbt=series(inc, "pbt"),
            net_profit=series(inc, "net_profit"), eps=series(inc, "eps", 1.0), equity=series(bal, "equity"),
            borrowings=[x if x is not None else 0.0 for x in series(bal, "borrowings")],
            total_assets=series(bal, "total_assets"), fixed_assets=series(bal, "fixed_assets"),
            cwip=[x if x is not None else 0.0 for x in series(bal, "cwip")],
            cfo=series(cash, "cfo"), fcf=series(cash, "fcf"))
        price = info.get("currentPrice") or info.get("regularMarketPrice")
        quote = Quote(price=price, market_cap_cr=(info.get("marketCap") or 0) / CR or None,
                      pe_ttm=info.get("trailingPE"), high_52w=info.get("fiftyTwoWeekHigh"),
                      low_52w=info.get("fiftyTwoWeekLow"), book_value=info.get("bookValue"),
                      as_of=raw["fetched_at"])
        rnd = None
        if inc.get("rnd") and dates[-1] in inc["rnd"] and annual.sales[-1]:
            rnd = inc["rnd"][dates[-1]] / CR / annual.sales[-1] * 100
        qs = qi.get("sales") or {}
        qn = qi.get("net_profit") or {}
        last_q = sorted(qs.keys())[-1] if qs else None
        prov = Provenance(provider="yahoo-finance (yfinance, delayed/EOD)",
                          url=f"https://finance.yahoo.com/quote/{ticker}", fetched_at=raw["fetched_at"])
        c = CompanyData(
            symbol=entry["symbol"], yahoo_ticker=ticker, name=info.get("longName") or entry.get("name", ""),
            sector=entry.get("sector", ""), tier=entry.get("tier", ""), themes=entry.get("themes", []),
            is_bfsi=bfsi, about=info.get("longBusinessSummary") or "", quote=quote, annual=annual,
            qtr_sales=qs[last_q] / CR if last_q else None,
            qtr_net_profit=qn[last_q] / CR if last_q and last_q in qn else None,
            rnd_pct_sales=rnd)
        c.price_dates = [d for d, _ in raw["closes"]]
        c.price_close = [v for _, v in raw["closes"]]
        c.analyst = analyst_from_info(info, raw.get("fetched_at"))
        c.events = events_from_info(info)
        c.conglomerate = bool(entry.get("conglomerate"))
        c.utility = bool(entry.get("utility"))
        if True:  # own PE history for every stock (conglomerate P/E test, bank valuation anchor)
            # own PE history: fiscal-year-end close / that year's EPS, median over the years Yahoo covers
            pes = []
            for d, e in zip(dates, annual.eps):
                hit = close_on_or_before(c.price_dates, c.price_close, str(d)[:10]) if c.price_dates else None
                if hit and hit[1] and e and e > 0:
                    pes.append(hit[1] / e)
            if len(pes) >= 3:
                c.own_pe_median_5y = median(pes)
                c.own_pe_median_note = (f"approximate: median of {len(pes)} fiscal-year-end PEs "
                                        "(Yahoo close / that year's EPS)")
            if c.conglomerate:
                c.segment_note = "Segment split is not in the Yahoo feed"
        if info.get("heldPercentInsiders") is not None:
            c.warnings.append("Yahoo gives only a single insider-holding figure, so the promoter-holding trend is unavailable")
        for k in ("quote", "annual", "prices", "peers", "about"):
            c.provenance[k] = prov
        if annual.operating_profit and all(x is None for x in annual.operating_profit):
            c.warnings.append("EBITDA not reported by Yahoo for this company")
        return c

    def peer_rows(self, entry: Dict[str, Any], warnings: List[str]) -> List[Peer]:
        """The configured peers: P/E, market cap, latest-quarter margin, ROE and P/B."""
        out = []
        for sym in entry.get("peers", []):
            try:
                raw = self._fetch(sym + ".NS")
            except Exception as e:  # a peer failing must not break the company
                warnings.append(f"peer {sym} unavailable: {e}")
                continue
            info, qi = raw["info"], raw["rows"]["q_income"]
            qs, qn = qi.get("sales") or {}, qi.get("net_profit") or {}
            lq = sorted(qs.keys())[-1] if qs else None
            roe = info.get("returnOnEquity")
            out.append(Peer(name=sym, pe=info.get("trailingPE"),
                            market_cap_cr=(info.get("marketCap") or 0) / CR or None,
                            np_qtr_cr=qn[lq] / CR if lq and lq in qn else None,
                            sales_qtr_cr=qs[lq] / CR if lq else None,
                            roe_pct=roe * 100 if isinstance(roe, (int, float)) else None,
                            pb=info.get("priceToBook")))
        return out

    def get_company(self, entry: Dict[str, Any]) -> CompanyData:
        ticker = entry["symbol"] + ".NS"
        c = self._company_from_raw(entry, self._fetch(ticker), ticker)
        peers = [Peer(name=c.symbol, pe=c.quote.pe_ttm, market_cap_cr=c.quote.market_cap_cr,
                      np_qtr_cr=c.qtr_net_profit, sales_qtr_cr=c.qtr_sales, is_self=True)]
        c.peers = peers + self.peer_rows(entry, c.warnings)
        return c

    def get_benchmark(self) -> BenchmarkData:
        key = "yahoo:^NSEI:hist"
        hit = None if self.force else self.cache.get(key, PRICE_TTL)
        if not hit:
            h = self.yf.Ticker("^NSEI").history(period="2y", interval="1d")
            hit = {"closes": [[str(i)[:10], float(v)] for i, v in h["Close"].items() if v == v], "fetched_at": _now()}
            self.cache.put(key, hit)
        return BenchmarkData(name="Nifty 50", dates=[d for d, _ in hit["closes"]], close=[v for _, v in hit["closes"]],
                             provenance=Provenance(provider="yahoo-finance (yfinance)",
                                                   url="https://finance.yahoo.com/quote/%5ENSEI", fetched_at=hit["fetched_at"]))
