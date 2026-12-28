"""Deterministic 100-point crypto scoring rubric (zero black box).

Same rules as the equity engine: every sub-score records raw inputs, formula, band table and points.
An unavailable sub-metric is excluded from its pillar's denominator and the pillar is normalised:
    pillar_score = earned / available_max * pillar_max

Pillars (100):
  1 Size & Liquidity           20  market cap 10, 24h volume 5, turnover 5
  2 Risk: Volatility & Drawdown 25 annualised volatility 10, 52-week max drawdown 10, distance from ATH 5
  3 Momentum & Trend           20  13-week return 5, 52-week return 5, 26 weeks vs BTC 5, price vs 30-week average 5
  4 Supply & Tokenomics        15  hard cap 5, float (circulating / total) 10
  5 Adoption & Track Record    20  years of trading history 5, market-cap rank 5, own-chain DeFi TVL 10
                                   (TVL only applies to smart-contract platforms; for other roles it is
                                    "Not applicable" and the pillar is normalised, documented in docs/RUBRIC.md)
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .indicators import ann_vol_weekly, max_drawdown, ret, sma
from .schema import CoinData

UNAVAILABLE = "Data Unavailable"
NOT_APPLICABLE = "Not applicable"
# Trend guard (this app's documented assumption, switchable): a coin far below its 30-week average is in a
# falling trend, so the verdict is capped at Hold even when structural pillars score well.
TREND_GUARD = True
TREND_GUARD_GAP = -20.0
VERDICTS = [(80, "Strong Accumulate"), (65, "Accumulate"), (50, "Hold"), (35, "Watchlist"), (0, "Avoid")]


def verdict_for(score: float) -> str:
    for cut, label in VERDICTS:
        if score >= cut:
            return label
    return "Avoid"


def _r(x, nd=2):
    return None if x is None else round(x, nd)


def sub(key, label, max_pts, value, unit, formula, inputs, bands, points, note="", status=None):
    ok = value is not None and points is not None and status is None
    return {"key": key, "label": label, "max": max_pts,
            "value": _r(value, 4) if ok else None, "unit": unit, "formula": formula,
            "inputs": inputs, "bands": bands, "points": float(points) if ok else None,
            "status": "ok" if ok else (status or UNAVAILABLE), "note": note}


def ladder(value, steps, default=0.0):
    """steps [(threshold, points)] in order, first with value >= threshold wins."""
    if value is None:
        return None
    value = round(value, 6)
    for thr, pts in steps:
        if value >= thr:
            return pts
    return default


def ladder_le(value, steps, default=0.0):
    if value is None:
        return None
    value = round(value, 6)
    for thr, pts in steps:
        if value <= thr:
            return pts
    return default


def _pct(x):
    return None if x is None else x * 100


# ------------------------------------------------------------------ pillar 1
def pillar_size(c: CoinData) -> List[Dict[str, Any]]:
    mc, vol = c.market_cap_usd, c.volume_24h_usd
    out = [sub("mcap", "Market capitalisation", 10, mc and mc / 1e9, "USD bn",
               "price x circulating supply (source market_cap)", {"market_cap_usd": mc},
               [">= $100 bn: 10", "$20-100 bn: 8", "$5-20 bn: 6", "$1-5 bn: 4", "$0.2-1 bn: 2", "< $0.2 bn: 0"],
               ladder(mc and mc / 1e9, [(100, 10), (20, 8), (5, 6), (1, 4), (0.2, 2)])),
           sub("vol", "24-hour trading volume", 5, vol and vol / 1e6, "USD mn",
               "reported 24h volume across tracked exchanges", {"volume_24h_usd": vol},
               [">= $1,000 mn: 5", "$250-1,000 mn: 4", "$50-250 mn: 3", "$10-50 mn: 1", "< $10 mn: 0"],
               ladder(vol and vol / 1e6, [(1000, 5), (250, 4), (50, 3), (10, 1)]))]
    turn = vol / mc * 100 if vol and mc else None
    pts = None
    if turn is not None:
        pts = 5 if 2 <= turn <= 25 else 3 if (1 <= turn < 2 or 25 < turn <= 50) else 1 if 0.5 <= turn < 1 else 0
    out.append(sub("turnover", "Daily turnover (volume / market cap)", 5, turn, "%",
                   "24h volume / market cap x 100", {"volume_24h_usd": vol, "market_cap_usd": mc},
                   ["2-25%: 5 (healthy two-way market)", "1-2% or 25-50%: 3", "0.5-1%: 1",
                    "< 0.5% (thin) or > 50% (froth / wash risk): 0"], pts))
    return out


# ------------------------------------------------------------------ pillar 2
def pillar_risk(c: CoinData) -> List[Dict[str, Any]]:
    cl = c.weekly_close
    v = ann_vol_weekly(cl)
    dd = max_drawdown(cl)
    ath = c.pct_from_ath
    n = len(cl)
    return [
        sub("vol_ann", "Annualised volatility (weekly)", 10, _pct(v), "%",
            "stdev of weekly log returns x sqrt(52)", {"weekly_closes": n},
            ["< 45%: 10", "45-60%: 8", "60-75%: 6", "75-90%: 4", "90-110%: 2", "> 110%: 0"],
            ladder_le(_pct(v), [(45, 10), (60, 8), (75, 6), (90, 4), (110, 2)])),
        sub("mdd", "Worst fall in the last 52 weeks", 10, _pct(dd), "%",
            "min over weeks of (close / running peak close - 1), weekly closes",
            {"weekly_closes": n, "peak": max(cl) if cl else None, "low": min(cl) if cl else None},
            ["better than -30%: 10", "-30 to -45%: 8", "-45 to -60%: 6", "-60 to -75%: 4", "-75 to -85%: 2",
             "worse than -85%: 0"],
            ladder(_pct(dd), [(-30, 10), (-45, 8), (-60, 6), (-75, 4), (-85, 2)])),
        sub("ath", "Distance from all-time high", 5, ath, "%",
            "price / all-time high - 1 (source percent_from_price_ath)", {"ath_usd": c.ath_usd, "ath_date": c.ath_date},
            ["within -20%: 5", "-20 to -40%: 4", "-40 to -60%: 3", "-60 to -75%: 2", "-75 to -90%: 1",
             "worse than -90%: 0"],
            ladder(ath, [(-20, 5), (-40, 4), (-60, 3), (-75, 2), (-90, 1)]),
            note="Measures how badly past buyers have been hurt and how much the asset has recovered. "
                 "A deep discount is not by itself a bargain."),
    ]


# ------------------------------------------------------------------ pillar 3
def pillar_momentum(c: CoinData, btc: Optional[CoinData]) -> List[Dict[str, Any]]:
    cl = c.weekly_close
    r13, r52, r26 = ret(cl, 13), ret(cl, 52), ret(cl, 26)
    out = [
        sub("r13", "13-week return", 5, _pct(r13), "%", "last weekly close / close 13 weeks earlier - 1",
            {"now": cl[-1] if cl else None, "then": cl[-14] if len(cl) > 13 else None},
            ["> +25%: 5", "+10 to +25%: 4", "0 to +10%: 3", "-15 to 0%: 2", "-30 to -15%: 1", "< -30%: 0"],
            ladder(_pct(r13), [(25.0001, 5), (10, 4), (0, 3), (-15, 2), (-30, 1)])),
        sub("r52", "52-week return", 5, _pct(r52), "%", "last weekly close / close 52 weeks earlier - 1",
            {"now": cl[-1] if cl else None, "then": cl[-53] if len(cl) > 52 else None},
            ["> +50%: 5", "+15 to +50%: 4", "0 to +15%: 3", "-25 to 0%: 2", "-50 to -25%: 1", "< -50%: 0"],
            ladder(_pct(r52), [(50.0001, 5), (15, 4), (0, 3), (-25, 2), (-50, 1)])),
    ]
    rel, rel_in, pts, status = None, {}, None, None
    if c.symbol == "BTC":
        status = NOT_APPLICABLE
    elif btc is not None:
        b26 = ret(btc.weekly_close, 26)
        if r26 is not None and b26 is not None:
            rel = ((1 + r26) / (1 + b26) - 1) * 100
            rel_in = {"coin_26w_%": _r(r26 * 100), "btc_26w_%": _r(b26 * 100)}
            pts = ladder(rel, [(15.0001, 5), (5, 4), (-5, 3), (-15, 2), (-30, 1)])
    out.append(sub("rel_btc", "26-week strength vs Bitcoin", 5, rel, "%",
                   "(1 + coin 26-week return) / (1 + BTC 26-week return) - 1", rel_in,
                   ["> +15%: 5", "+5 to +15%: 4", "-5 to +5%: 3", "-15 to -5%: 2", "-30 to -15%: 1", "< -30%: 0"],
                   pts, note="Bitcoin is the benchmark, so this does not apply to BTC itself." if status else "",
                   status=status))
    ma = sma(cl, 30)
    gap = (cl[-1] / ma - 1) * 100 if ma else None
    out.append(sub("ma30", "Price vs 30-week average", 5, gap, "%", "last close / average of last 30 weekly closes - 1",
                   {"last_close": cl[-1] if cl else None, "sma30w": _r(ma, 6)},
                   ["above the average: 5", "0 to -10% below: 3", "-10 to -25% below: 1", "more than 25% below: 0"],
                   ladder(gap, [(0, 5), (-10, 3), (-25, 1)])))
    return out


# ------------------------------------------------------------------ pillar 4
def pillar_supply(c: CoinData) -> List[Dict[str, Any]]:
    circ = c.market_cap_usd / c.price_usd if c.market_cap_usd and c.price_usd else None
    capped = c.max_supply is not None
    fl = circ / c.total_supply * 100 if circ and c.total_supply else None
    if fl is not None:
        fl = min(fl, 100.0)
    return [
        sub("cap", "Hard cap on supply", 5, 1.0 if capped else 0.0, "yes=1",
            "source max_supply > 0", {"max_supply": c.max_supply},
            ["fixed maximum supply: 5", "no fixed cap: 1"], 5 if capped else 1,
            note="" if capped else "No fixed cap. Some uncapped coins burn fees (Ethereum), others issue new coins "
                                    "every year (Dogecoin); free feeds do not report the net issuance rate."),
        sub("float", "Float: circulating / total supply", 10, fl, "%",
            "(market cap / price) / total supply x 100",
            {"circulating_est": _r(circ, 0), "total_supply": c.total_supply},
            [">= 95%: 10", "85-95%: 8", "70-85%: 5", "50-70%: 2", "< 50%: 0"],
            ladder(fl, [(95, 10), (85, 8), (70, 5), (50, 2)]),
            note="Coins that exist but are not yet circulating (escrow, treasury, team or investor unlocks) can be "
                 "sold into the market later."),
    ]


# ------------------------------------------------------------------ pillar 5
def _years_since(iso: Optional[str], now: datetime) -> Optional[float]:
    if not iso:
        return None
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (now - t).days / 365.25


def pillar_adoption(c: CoinData, as_of: datetime) -> List[Dict[str, Any]]:
    yrs = _years_since(c.first_data_at, as_of)
    out = [
        sub("age", "Years of trading history", 5, yrs, "years", "as-of date - first price record at source",
            {"first_data_at": c.first_data_at},
            [">= 10 years: 5", "7-10: 4", "5-7: 3", "3-5: 2", "1-3: 1", "< 1: 0"],
            ladder(yrs, [(10, 5), (7, 4), (5, 3), (3, 2), (1, 1)]),
            note="Survived more full boom-and-bust cycles."),
        sub("rank", "Market-cap rank", 5, c.rank, "rank", "source rank (1 = largest, stablecoins included)",
            {"rank": c.rank}, ["top 5: 5", "6-10: 4", "11-20: 3", "21-50: 2", "51-100: 1", "> 100: 0"],
            ladder_le(c.rank, [(5, 5), (10, 4), (20, 3), (50, 2), (100, 1)])),
    ]
    if c.role != "platform":
        out.append(sub("tvl", "DeFi value locked on its own chain", 10, None, "USD bn",
                       "DeFiLlama chain TVL", {"chain_tvl_usd": c.chain_tvl_usd},
                       [">= $10 bn: 10", "$2-10 bn: 8", "$0.5-2 bn: 6", "$0.1-0.5 bn: 4", "$20-100 mn: 2", "> 0: 1"],
                       None, note=f"Role is '{c.role_label}'. TVL measures smart-contract use, so it is not a fair "
                                  "test here; the pillar is scored on the other two items.", status=NOT_APPLICABLE))
    else:
        tv = c.chain_tvl_usd / 1e9 if c.chain_tvl_usd is not None else None
        out.append(sub("tvl", "DeFi value locked on its own chain", 10, tv, "USD bn", "DeFiLlama chain TVL",
                       {"chain_tvl_usd": c.chain_tvl_usd},
                       [">= $10 bn: 10", "$2-10 bn: 8", "$0.5-2 bn: 6", "$0.1-0.5 bn: 4", "$20-100 mn: 2", "> 0: 1"],
                       ladder(tv, [(10, 10), (2, 8), (0.5, 6), (0.1, 4), (0.02, 2), (1e-12, 1)])))
    return out


PILLARS = [("size", "Size & Liquidity", 20), ("risk", "Risk: Volatility & Drawdown", 25),
           ("momentum", "Momentum & Trend", 20), ("supply", "Supply & Tokenomics", 15),
           ("adoption", "Adoption & Track Record", 20)]


def score_coin(c: CoinData, btc: Optional[CoinData], as_of: Optional[datetime] = None) -> Dict[str, Any]:
    as_of = as_of or datetime.now(timezone.utc)
    makers = {"size": lambda: pillar_size(c), "risk": lambda: pillar_risk(c),
              "momentum": lambda: pillar_momentum(c, btc), "supply": lambda: pillar_supply(c),
              "adoption": lambda: pillar_adoption(c, as_of)}
    pillars = []
    for key, label, pmax in PILLARS:
        subs = makers[key]()
        assert abs(sum(s["max"] for s in subs) - pmax) < 1e-9, key
        avail = [s for s in subs if s["status"] == "ok"]
        amax = sum(s["max"] for s in avail)
        earned = sum(s["points"] for s in avail)
        score = earned / amax * pmax if amax else None
        pillars.append({"key": key, "label": label, "max": pmax, "earned_raw": earned, "available_max": amax,
                        "score": _r(score), "normalised": 0 < amax < pmax,
                        "formula": f"{earned:g} earned / {amax:g} available x {pmax}" if amax else UNAVAILABLE,
                        "subs": subs})
    usable = [p for p in pillars if p["score"] is not None]
    umax = sum(p["max"] for p in usable)
    total = sum(p["score"] for p in usable) / umax * 100 if umax else 0.0
    n_all = sum(len(p["subs"]) for p in pillars)
    n_ok = sum(1 for p in pillars for s in p["subs"] if s["status"] == "ok")
    n_na = sum(1 for p in pillars for s in p["subs"] if s["status"] == NOT_APPLICABLE)
    raw_verdict = verdict_for(total)
    verdict, guard = raw_verdict, None
    ma = next(x for p in pillars if p["key"] == "momentum" for x in p["subs"] if x["key"] == "ma30")
    if TREND_GUARD and ma["value"] is not None and ma["value"] < TREND_GUARD_GAP and \
            raw_verdict in ("Strong Accumulate", "Accumulate"):
        verdict = "Hold"
        guard = (f"Trend guard: price is {abs(ma['value']):.0f}% below its 30-week average (rule: more than "
                 f"{abs(TREND_GUARD_GAP):.0f}% below caps the verdict at Hold). Score alone says {raw_verdict}.")
    return {"total": _r(total, 1), "verdict": verdict, "verdict_from_score": raw_verdict, "trend_guard": guard,
            "pillars": pillars,
            "coverage": {"sub_metrics_available": n_ok, "sub_metrics_not_applicable": n_na,
                         "sub_metrics_total": n_all},
            "total_formula": "sum of pillar scores" if umax == 100 else
            f"sum of available pillar scores / {umax} x 100"}
