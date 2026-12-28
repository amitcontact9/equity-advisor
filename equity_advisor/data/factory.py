"""One place that builds the adapter for a source name, used by the CLI and the app."""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCES = ("hybrid", "yahoo", "capture")


def make_adapter(source: str = "hybrid", force: bool = False):
    from .screener_capture import ScreenerCaptureAdapter
    cap = ScreenerCaptureAdapter(os.path.join(ROOT, "raw_capture"))
    if source == "capture":
        return cap
    from .cache import Cache
    from .yahoo_adapter import YahooAdapter
    ya = YahooAdapter(Cache(os.path.join(ROOT, "cache", "market_cache.sqlite")), pause_s=1.0)  # paced for 200 stocks
    ya.force = force
    if source == "yahoo":
        return ya
    from .hybrid import HybridAdapter
    return HybridAdapter(cap, ya)
