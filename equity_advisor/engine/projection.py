"""Forward price ranges, entry zone, stop-loss and plain scenario lines.

Everything here is a fixed, written-down rule on numbers the app already has. Nothing is a
forecast: the ranges show where the model's own values and the share's normal ups and downs
would put the price, if those assumptions held.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from ..schema import CompanyData

HORIZONS = [3, 6, 12, 24]          # months
CONVERGE_MONTHS = 24               # the price is assumed to close the gap to each scenario value over 2 years
MARGIN_OF_SAFETY = 0.10            # entry zone top = base value less 10%
STOP_SWING_MULT = 1.5             # stop = 1.5 x one month's normal swing below the price
STOP_DMA_BUFFER = 0.02             # or just under the 200-day average, if that is closer
MIN_ROOM = 0.03                    # never closer than 3% to the price
FAR = (0.4, 2.5)                   # model value / price outside this band: no entry zone


def _rupees(x: Optional[float]) -> str:
    if x is None:
        return "n/a"
    return f"₹{x:,.0f}"


def _pct(new: float, old: float) -> str:
    d = (new / old - 1) * 100
    return f"{d:+.0f}%"


def _closes(c: CompanyData) -> List[float]:
    return [x for x in (c.price_close or []) if x]


def annual_volatility(closes: List[float], days: int = 250) -> Optional[float]:
    xs = closes[-(days + 1):]
    if len(xs) < 60:
        return None
    rets = [math.log(b / a) for a, b in zip(xs, xs[1:]) if a > 0 and b > 0]
    m = sum(rets) / len(rets)
    var = sum((r - m) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(250)


def avg_daily_move(closes: List[float], n: int = 14) -> Optional[float]:
    xs = closes[-(n + 1):]
    if len(xs) < n + 1:
        return None
    return sum(abs(b - a) for a, b in zip(xs, xs[1:])) / n


def sma(closes: List[float], n: int) -> Optional[float]:
    return sum(closes[-n:]) / n if len(closes) >= n else None


# ------------------------------------------------------------------ scenario lines
def scenario_lines(c: CompanyData, val: Dict[str, Any]) -> Dict[str, str]:
    """One everyday sentence per scenario, with the company's own numbers."""
    if val.get("status") != "ok":
        return {}
    sc, price = val["scenarios"], c.quote.price
    out = {}
    if c.is_bfsi:
        peer = val["inputs"].get("peer_median_pe")
        for k, word in (("bear", "Careful case"), ("base", "Middle case"), ("bull", "Hopeful case")):
            s = sc[k]
            buyers = ("less than" if peer and s["target_pe"] < peer * 0.98 else
                      "more than" if peer and s["target_pe"] > peer * 1.02 else "about the same as")
            out[k] = (f"{word}: profit grows {s['eps_growth_pct']:.0f}% a year and buyers pay {s['target_pe']:.0f} times "
                      f"a year's profit, {buyers} for similar banks ({peer:.0f} times), so one share would be worth about "
                      f"{_rupees(s['fair_value_per_share'])} ({_pct(s['fair_value_per_share'], price)} from today's "
                      f"{_rupees(price)}).")
        return out
    g = val.get("inputs", {}).get("rev_cagr_3y_pct")
    for k, word, how in (("bear", "Careful case", "slows to"), ("base", "Middle case", "keeps going at"),
                         ("bull", "Hopeful case", "speeds up to")):
        s = sc[k]
        out[k] = (f"{word}: sales growth {how} {s['stage1_growth_pct']:.0f}% a year for 5 years"
                  + (f" (it was {g:.0f}% a year in the last 3)" if k == "base" and g is not None else "")
                  + f", and investors expect a {s['discount_rate_pct']:.0f}% yearly return on their money, so one share "
                  f"would be worth about {_rupees(s['fair_value_per_share'])} ({_pct(s['fair_value_per_share'], price)} "
                  f"from today's {_rupees(price)}).")
    base = sc["base"]["fair_value_per_share"]
    if base and price and not (FAR[0] < base / price < FAR[1]):
        out["note"] = ("These sums are very far from the market price. For a group with big new businesses, or one spending "
                       "heavily now for later, a cash-based sum misses much of what buyers are paying for, so do not read "
                       "them as targets.")
    if val.get("reliability") == "low":
        out["note"] = ("This company turns little of its profit into spare cash, so this cash-based sum understates it. "
                       "Treat these values as a floor, not a target.")
    return out


# ------------------------------------------------------------------ forward ranges
def projection(c: CompanyData, val: Dict[str, Any]) -> Dict[str, Any]:
    price = c.quote.price
    closes = _closes(c)
    vol = annual_volatility(closes)
    usable = val.get("status") == "ok" and val.get("reliability") != "low"
    far = False
    if usable and price:
        base = (val["scenarios"].get("base") or {}).get("fair_value_per_share")
        far = not base or not (FAR[0] < base / price < FAR[1])
        usable = not far
    rule = ("Each scenario's path closes the gap between today's price and that scenario's model value step by step "
            f"over {CONVERGE_MONTHS} months (price x (value / price) ^ (months / {CONVERGE_MONTHS})). The shaded band is "
            "the share's normal ups and downs: the middle path times e^(+/- yearly volatility x square root of years), "
            "which holds about 2 out of 3 outcomes if the past year's swings repeat.")
    if not price:
        return {"status": "Data Unavailable", "note": "No price"}
    pts = []
    for h in HORIZONS:
        t = h / 12
        row = {"months": h}
        if usable:
            for k in ("bear", "base", "bull"):
                fv = val["scenarios"][k]["fair_value_per_share"]
                row[k] = round(price * (fv / price) ** (min(h, CONVERGE_MONTHS) / CONVERGE_MONTHS), 1) if fv and fv > 0 else None
            mid = row["base"] or price
        else:
            mid = price
        if vol:
            row["band_low"] = round(mid * math.exp(-vol * math.sqrt(t)), 1)
            row["band_high"] = round(mid * math.exp(vol * math.sqrt(t)), 1)
        pts.append(row)
    out = {"status": "ok", "price": price, "points": pts, "rule": rule,
           "volatility_pct": round(vol * 100, 1) if vol else None,
           "uses_model_values": usable,
           "note": ("Not a forecast. These are where the model's own values and the share's usual swings would put the "
                    "price if the assumptions held; news, results and the market can move it anywhere.")}
    if far:
        out["note"] = ("The model's middle value is too far from the market price to draw sensible paths, so only the "
                       "share's normal ups and downs around today's price are shown. " + out["note"])
        out["caution"] = "The model value is very far from today's price; the paths are left out rather than shown misleadingly."
    elif not usable:
        out["note"] = ("The value model is not reliable for this company, so only the share's normal ups and downs around "
                       "today's price are shown. " + out["note"])
    big = [k for k in ("bear", "bull") if usable and val["scenarios"][k]["fair_value_per_share"]
           and not (0.33 < val["scenarios"][k]["fair_value_per_share"] / price < 3)]
    if big:
        out["caution"] = "One of the model's cases is very far from today's price, so treat these paths with extra caution."
    return out


# ------------------------------------------------------------------ entry zone and stop-loss
def entry_zone(c: CompanyData, val: Dict[str, Any]) -> Dict[str, Any]:
    price = c.quote.price
    closes = _closes(c)
    d200 = sma(closes, 200)
    rule = (f"Zone top = middle-case value less a {MARGIN_OF_SAFETY * 100:.0f}% safety cushion. Zone bottom = the "
            "careful-case value or the 200-day average price, whichever is higher.")
    if val.get("status") != "ok":
        return {"status": "Data Unavailable", "rule": rule, "line": "No entry zone: the value model has no data for this company."}
    if val.get("reliability") == "low":
        return {"status": "Not meaningful", "rule": rule,
                "line": ("No entry zone: this company turns little of its profit into spare cash, so the value model only "
                         "gives a floor and a zone from it would mislead.")}
    base = val["scenarios"]["base"]["fair_value_per_share"]
    bear = val["scenarios"]["bear"]["fair_value_per_share"]
    if not base or not (FAR[0] < base / price < FAR[1]):
        return {"status": "Not meaningful", "rule": rule,
                "line": (f"No entry zone: the model's middle value ({_rupees(base)}) is too far from the market price "
                         f"({_rupees(price)}) to set a sensible buying range. Usually the sum misses something, such as "
                         "heavy spending on new businesses that has not paid off yet.")}
    top = base * (1 - MARGIN_OF_SAFETY)
    bottom = max(x for x in (bear, d200) if x is not None) if (bear or d200) else top * 0.9
    note = ""
    if bottom >= top:
        bottom, note = top * 0.9, " The careful value and the 200-day average are above the zone top, so the bottom is set 10% under the top."
    if price > top:
        where = "above"
        line = (f"Today's price {_rupees(price)} is above the zone {_rupees(bottom)} to {_rupees(top)}, so the model says "
                "wait for a lower price.")
    elif price >= bottom:
        where = "inside"
        line = (f"Today's price {_rupees(price)} is inside the zone {_rupees(bottom)} to {_rupees(top)}: the model's "
                "price for building a position in steps.")
    else:
        where = "below"
        line = (f"Today's price {_rupees(price)} is below the zone {_rupees(bottom)} to {_rupees(top)}. That can be good "
                "value, or a sign the market expects worse results; check the red flags and news first.")
    return {"status": "ok", "rule": rule + note, "low": round(bottom, 1), "high": round(top, 1), "price": price,
            "where": where, "line": line,
            "inputs": {"base_value": base, "bear_value": bear, "dma200": round(d200, 1) if d200 else None,
                       "margin_of_safety_pct": MARGIN_OF_SAFETY * 100}}


def stop_loss(c: CompanyData) -> Dict[str, Any]:
    """A volatility stop for a months-long holding, tightened to just under the 200-day average when that is closer."""
    price = c.quote.price
    closes = _closes(c)
    vol = annual_volatility(closes)
    d200 = sma(closes, 200)
    rule = (f"Risk rule, not advice: the higher of (a) today's price less {STOP_SWING_MULT} x one month's normal swing "
            f"(yearly volatility x square root of 1/12) and (b) {STOP_DMA_BUFFER * 100:.0f}% under the 200-day average, "
            f"when the price is above that average; never closer than {MIN_ROOM * 100:.0f}% to the price.")
    if not price or vol is None:
        return {"status": "Data Unavailable", "rule": rule}
    swing = vol * math.sqrt(1 / 12)
    a = price * (1 - STOP_SWING_MULT * swing)
    b = d200 * (1 - STOP_DMA_BUFFER) if d200 and d200 < price else None
    level = max(x for x in (a, b) if x is not None)
    level = min(level, price * (1 - MIN_ROOM))
    return {"status": "ok", "level": round(level, 1), "rule": rule, "price": price,
            "distance_pct": round((level / price - 1) * 100, 1),
            "inputs": {"monthly_swing_pct": round(swing * 100, 1), "volatility_stop": round(a, 1),
                       "dma200": round(d200, 1) if d200 else None, "dma_stop": round(b, 1) if b else None},
            "line": (f"If you buy, a common way to limit a loss is to sell if the price closes below {_rupees(level)}, "
                     f"{abs((level / price - 1) * 100):.0f}% under today's {_rupees(price)}.")}
