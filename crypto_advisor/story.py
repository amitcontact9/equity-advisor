"""Plain-English lines built only from the scored numbers (no free text from any source)."""
from __future__ import annotations

from typing import Any, Dict, List

from .schema import CoinData


def _sub(score, key):
    for p in score["pillars"]:
        for s in p["subs"]:
            if s["key"] == key:
                return s
    return None


def story(c: CoinData, score: Dict[str, Any]) -> Dict[str, List[str]]:
    good, risk = [], []
    g = lambda k: _sub(score, k)
    mc = g("mcap")
    if mc and mc["points"] is not None and mc["points"] >= 8:
        good.append(f"One of the largest crypto assets: market cap about ${mc['value']:,.0f} bn, so it trades deeply.")
    if g("turnover") and g("turnover")["points"] == 5:
        good.append(f"Healthy daily trading: {g('turnover')['value']:.1f}% of its value changes hands in 24 hours.")
    if g("cap") and g("cap")["points"] == 5:
        good.append("Supply is capped, so new issuance cannot dilute holders without limit.")
    fl = g("float")
    if fl and fl["value"] is not None and fl["value"] >= 95:
        good.append(f"{fl['value']:.0f}% of all coins already circulate, so little supply is waiting to unlock.")
    elif fl and fl["value"] is not None and fl["value"] < 85:
        risk.append(f"Only {fl['value']:.0f}% of coins circulate; the rest can come to market later and weigh on price.")
    tv = g("tvl")
    if tv and tv["status"] == "ok" and tv["value"] is not None and tv["value"] >= 2:
        good.append(f"Real usage: about ${tv['value']:.1f} bn is locked in apps on its own chain (DeFiLlama).")
    ag = g("age")
    if ag and ag["value"] and ag["value"] >= 10:
        good.append(f"{ag['value']:.0f} years of trading history through several crashes.")
    v = g("vol_ann")
    if v and v["value"] is not None:
        risk.append(f"Swings hard: annualised volatility {v['value']:.0f}% (Nifty 50 is usually 12-20%).")
    dd = g("mdd")
    if dd and dd["value"] is not None and dd["value"] <= -45:
        risk.append(f"Fell {abs(dd['value']):.0f}% from its 52-week peak at the worst point.")
    ath = g("ath")
    if ath and ath["value"] is not None and ath["value"] <= -60:
        risk.append(f"Still {abs(ath['value']):.0f}% below its all-time high of ${c.ath_usd:,.4g}.")
    ma = g("ma30")
    if ma and ma["value"] is not None and ma["value"] < 0:
        risk.append(f"Price is {abs(ma['value']):.0f}% below its 30-week average: the trend is down.")
    elif ma and ma["value"] is not None:
        good.append(f"Price is {ma['value']:.0f}% above its 30-week average: the trend is up.")
    rel = g("rel_btc")
    if rel and rel["status"] == "ok" and rel["value"] is not None:
        (good if rel["value"] > 5 else risk if rel["value"] < -5 else good).append(
            f"Over 26 weeks it did {'better' if rel['value'] >= 0 else 'worse'} than Bitcoin by "
            f"{abs(rel['value']):.0f}%.")
    if c.role == "meme":
        risk.append("Meme coin: price rests mainly on popularity and social media, not on fees or cash flow.")
    return {"why_consider": good[:4], "watch_out": risk[:5]}
