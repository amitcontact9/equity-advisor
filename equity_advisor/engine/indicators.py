"""Pure, deterministic math helpers. No I/O, no randomness."""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from typing import List, Optional, Sequence


def cagr(start: Optional[float], end: Optional[float], years: int) -> Optional[float]:
    """Compound annual growth in %; None when undefined (missing or non-positive base/end)."""
    if start is None or end is None or years <= 0 or start <= 0 or end <= 0:
        return None
    return ((end / start) ** (1.0 / years) - 1.0) * 100.0


def sma(values: Sequence[float], n: int) -> Optional[float]:
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def rsi_wilder(closes: Sequence[float], n: int = 14) -> Optional[float]:
    """Wilder's RSI on the full series (seed = simple average of first n moves)."""
    if len(closes) < n + 1:
        return None
    gains, losses = [], []
    for a, b in zip(closes[:-1], closes[1:]):
        d = b - a
        gains.append(max(d, 0.0)); losses.append(max(-d, 0.0))
    avg_g = sum(gains[:n]) / n
    avg_l = sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):
        avg_g = (avg_g * (n - 1) + g) / n
        avg_l = (avg_l * (n - 1) + l) / n
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return 100.0 - 100.0 / (1.0 + rs)


def close_on_or_before(dates: Sequence[str], closes: Sequence[float], target: str):
    """Latest (date, close) with date <= target (ISO strings); None if none."""
    best = None
    for d, c in zip(dates, closes):
        if d <= target:
            best = (d, c)
        else:
            break
    return best


def months_back(iso_day: str, days: int = 182) -> str:
    y, m, d = (int(x) for x in iso_day.split("-"))
    return (date(y, m, d) - timedelta(days=days)).isoformat()


def safe_div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def med(values: List[Optional[float]]) -> Optional[float]:
    v = [x for x in values if x is not None]
    return median(v) if v else None
