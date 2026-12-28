import math
from typing import List, Optional


def ret(closes: List[float], weeks: int) -> Optional[float]:
    """Simple return over `weeks` weekly candles: last / close `weeks` candles earlier - 1."""
    if len(closes) <= weeks or closes[-1 - weeks] <= 0:
        return None
    return closes[-1] / closes[-1 - weeks] - 1


def ann_vol_weekly(closes: List[float]) -> Optional[float]:
    """Annualised volatility: stdev of weekly log returns x sqrt(52)."""
    if len(closes) < 10:
        return None
    lr = [math.log(b / a) for a, b in zip(closes[:-1], closes[1:]) if a > 0 and b > 0]
    n = len(lr)
    if n < 2:
        return None
    m = sum(lr) / n
    var = sum((x - m) ** 2 for x in lr) / (n - 1)
    return math.sqrt(var) * math.sqrt(52)


def max_drawdown(closes: List[float]) -> Optional[float]:
    """Worst peak-to-trough fall on weekly closes (negative number)."""
    if len(closes) < 2:
        return None
    peak, worst = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        worst = min(worst, c / peak - 1)
    return worst


def sma(closes: List[float], n: int) -> Optional[float]:
    if len(closes) < n:
        return None
    return sum(closes[-n:]) / n
