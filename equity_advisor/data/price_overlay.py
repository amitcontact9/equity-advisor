"""Price overlay: the captured fundamentals with fresh closing prices from Screener's free price
chart files, for the evening watch in a cloud run (which cannot reach Yahoo).

A price file is the JSON text Screener returns at
  https://www.screener.in/api/company/<screener_id>/chart/?q=Price&days=365
saved as <SYMBOL>.json (and NIFTY.json for the Nifty 50, screener_id 1272594).
P/E and market cap are rescaled by the price change, exactly as the hybrid adapter does on the PC.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..schema import BenchmarkData, CompanyData, Provenance
from .base import DataAdapter
from .screener_capture import ScreenerCaptureAdapter

NIFTY_ID = 1272594


def read_price_file(path: str) -> Tuple[List[str], List[float]]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    ds = next(d for d in data["datasets"] if d.get("metric") == "Price")
    vals = [(d, float(p)) for d, p in ds["values"] if p not in (None, "")]
    return [d for d, _ in vals], [p for _, p in vals]


def apply_new_prices(c: CompanyData, dates: List[str], closes: List[float], provider: str, url: str,
                     fetched_at: str, note_extra: str = "") -> float:
    """Replace prices on a captured company and rescale price-linked figures. Returns the price ratio."""
    old_px, new_px = c.quote.price, closes[-1]
    k = new_px / old_px if old_px else 1.0
    q = c.quote
    q.price = new_px
    if q.pe_ttm is not None:
        q.pe_ttm *= k
    if q.market_cap_cr is not None:
        q.market_cap_cr *= k
    window = closes[-250:]
    q.high_52w, q.low_52w = max(window), min(window)
    q.as_of = fetched_at
    c.price_dates, c.price_close = dates, closes
    for p in c.peers:
        if p.is_self:
            p.pe, p.market_cap_cr = q.pe_ttm, q.market_cap_cr
    prov = Provenance(provider=provider, url=url, fetched_at=fetched_at,
                      note=f"P/E and market cap rescaled from the capture by the price change ({k:.3f}x){note_extra}")
    c.provenance["quote"] = prov
    c.provenance["prices"] = prov
    return k


class PriceOverlayAdapter(DataAdapter):
    name = "screener-capture + fresh Screener prices"

    def __init__(self, capture: ScreenerCaptureAdapter, prices_dir: str):
        self.capture, self.prices_dir = capture, prices_dir

    def _file(self, sym: str) -> Optional[str]:
        p = os.path.join(self.prices_dir, f"{sym}.json")
        return p if os.path.exists(p) else None

    def _when(self, path: str) -> str:
        return datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).isoformat(timespec="seconds")

    def get_company(self, entry: Dict[str, Any]) -> CompanyData:
        c = self.capture.get_company(entry)
        f = self._file(entry["symbol"])
        if not f:
            c.warnings.append("No fresh price file for this run; using the capture's prices")
            return c
        d, p = read_price_file(f)
        sid = (self.capture.meta(entry["symbol"]) or {}).get("screener_id", "")
        apply_new_prices(c, d, p, "screener.in price chart endpoint (NSE closes)",
                         f"https://www.screener.in/api/company/{sid}/chart/?q=Price&days=365", self._when(f))
        return c

    def get_benchmark(self) -> BenchmarkData:
        f = self._file("NIFTY")
        if not f:
            return self.capture.get_benchmark()
        d, p = read_price_file(f)
        return BenchmarkData(name="Nifty 50", dates=d, close=p,
                             provenance=Provenance(provider="screener.in price chart endpoint (NSE closes)",
                                                   url=f"https://www.screener.in/api/company/{NIFTY_ID}/chart/?q=Price&days=365",
                                                   fetched_at=self._when(f)))
