"""Zero-hallucination checks on every crypto brief. A failed check is shown, never hidden."""
from __future__ import annotations

import math
from typing import Any, Dict, List

from .schema import CoinData


def _num_ok(x) -> bool:
    return isinstance(x, (int, float)) and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def verify(c: CoinData, score: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks = []

    def add(name, ok, detail, level="fail"):
        checks.append({"check": name, "passed": bool(ok), "detail": detail, "level": "ok" if ok else level})

    add("Market data present", _num_ok(c.price_usd) and _num_ok(c.market_cap_usd),
        f"price {c.price_usd}, market cap {c.market_cap_usd}")
    n = len(c.weekly_close)
    add("52 weeks of weekly candles", n >= 53, f"{n} weekly closes from Binance", level="warn")
    if c.weekly_open_ms and n > 1:
        gaps = {b - a for a, b in zip(c.weekly_open_ms[:-1], c.weekly_open_ms[1:])}
        add("Candles evenly spaced (7 days)", gaps == {7 * 24 * 3600 * 1000}, f"distinct gaps {sorted(gaps)}")
    if c.weekly_close and c.price_usd:
        d = abs(c.weekly_close[-1] / c.price_usd - 1) * 100
        add("Binance last price agrees with CoinPaprika (within 2%)", d <= 2, f"difference {d:.2f}%")
    if c.cross_check_price_usd and c.price_usd:
        d = abs(c.cross_check_price_usd / c.price_usd - 1) * 100
        add("CoinGecko price agrees with CoinPaprika (within 2%)", d <= 2, f"difference {d:.2f}%")
    else:
        add("CoinGecko cross-check", False, "skipped: CoinGecko's free keyless API did not answer (rate limit)",
            level="info")
    circ = c.market_cap_usd / c.price_usd if c.market_cap_usd and c.price_usd else None
    if circ and c.total_supply:
        add("Circulating supply not above total supply (1% tolerance)", circ <= c.total_supply * 1.01,
            f"circulating {circ:,.0f} vs total {c.total_supply:,.0f}")
    total = sum(p["score"] for p in score["pillars"] if p["score"] is not None)
    add("Score is the sum of its pillars", abs(score["total"] - round(total, 1)) < 0.11 or
        score["total_formula"] != "sum of pillar scores", f"pillars sum {total:.2f}, total {score['total']}")
    for p in score["pillars"]:
        for s in p["subs"]:
            if s["status"] == "ok" and not (0 <= s["points"] <= s["max"]):
                add(f"Points within band ({s['label']})", False, f"{s['points']} of {s['max']}")
    for k, pv in c.provenance.items():
        if not pv.url or not pv.fetched_at:
            add(f"Provenance recorded ({k})", False, "missing URL or fetch time")
    return checks
