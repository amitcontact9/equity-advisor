"""Transparent Bear / Base / Bull valuation. Every assumption is returned with
the result so the UI can print it. These are model outputs, not forecasts."""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..schema import CompanyData
from .indicators import cagr, safe_div

SCENARIOS = {
    # growth multiplier on 3Y revenue CAGR, discount rate, terminal growth
    "bear": {"growth_mult": 0.5, "discount_rate": 0.13, "terminal_growth": 0.04},
    "base": {"growth_mult": 1.0, "discount_rate": 0.12, "terminal_growth": 0.05},
    "bull": {"growth_mult": 1.3, "discount_rate": 0.11, "terminal_growth": 0.055},
}
GROWTH_CAP = 0.25          # no scenario grows FCF faster than 25%/yr
STAGE1_YEARS = 5           # explicit growth years
FADE_YEARS = 5             # linear fade to terminal growth


def dcf_value(fcf0: float, g1: float, r: float, tg: float) -> Dict[str, Any]:
    flows, f = [], fcf0
    pv = 0.0
    for yr in range(1, STAGE1_YEARS + FADE_YEARS + 1):
        if yr <= STAGE1_YEARS:
            g = g1
        else:
            k = yr - STAGE1_YEARS
            g = g1 + (tg - g1) * k / FADE_YEARS
        f = f * (1 + g)
        d = f / (1 + r) ** yr
        pv += d
        flows.append({"year": yr, "growth": round(g * 100, 2), "fcf_cr": round(f, 1), "pv_cr": round(d, 1)})
    tv = f * (1 + tg) / (r - tg)
    pv_tv = tv / (1 + r) ** (STAGE1_YEARS + FADE_YEARS)
    return {"pv_explicit_cr": round(pv, 1), "terminal_value_cr": round(tv, 1),
            "pv_terminal_cr": round(pv_tv, 1), "enterprise_value_cr": round(pv + pv_tv, 1), "flows": flows}


def valuation_outlook(c: CompanyData) -> Dict[str, Any]:
    q, a = c.quote, c.annual
    shares_cr = safe_div(q.market_cap_cr, q.price)   # crore shares implied by market cap / price
    if c.is_bfsi:
        return _bfsi_pb(c, shares_cr)
    fcf3 = [x for x in a.fcf[-3:] if x is not None]
    if len(fcf3) < 3:
        return {"method": "FCF DCF", "status": "Data Unavailable", "note": "Fewer than 3 years of free cash flow"}
    fcf0 = sum(fcf3) / 3
    rev_g = cagr(a.sales[-4], a.sales[-1], 3) if len(a.sales) >= 4 else None
    if fcf0 <= 0 or rev_g is None or shares_cr is None:
        return {"method": "FCF DCF", "status": "Not meaningful",
                "note": "3-year average free cash flow is not positive, so a cash-flow DCF would not mean anything",
                "inputs": {"fcf_3y_avg_cr": round(fcf0, 1), "rev_cagr_3y_pct": rev_g}}
    debt = a.borrowings[-1] or 0.0
    out = {"method": "Two-stage FCF DCF (5 yrs growth + 5 yrs linear fade + terminal)", "status": "ok",
           "inputs": {"fcf_3y_avg_cr": round(fcf0, 1), "fcf_years": a.years[-3:],
                      "rev_cagr_3y_pct": round(rev_g, 2), "borrowings_cr": debt,
                      "shares_cr": round(shares_cr, 3), "price": q.price},
           "assumptions_note": ("Starting FCF = 3-year average. Growth = 3Y revenue CAGR x scenario multiplier, capped at 25%. "
                                "Equity value = EV - borrowings; cash and investments are NOT added because the free feed "
                                "does not split them out, so values lean conservative for cash-rich companies."),
           "scenarios": {}}
    for name, sc in SCENARIOS.items():
        g1 = min(max(rev_g / 100 * sc["growth_mult"], 0.0), GROWTH_CAP)
        res = dcf_value(fcf0, g1, sc["discount_rate"], sc["terminal_growth"])
        eqv = res["enterprise_value_cr"] - debt
        fv = eqv / shares_cr
        out["scenarios"][name] = {
            "stage1_growth_pct": round(g1 * 100, 2), "discount_rate_pct": sc["discount_rate"] * 100,
            "terminal_growth_pct": sc["terminal_growth"] * 100, "equity_value_cr": round(eqv, 1),
            "fair_value_per_share": round(fv, 1), "upside_pct": round((fv / q.price - 1) * 100, 1),
            "detail": res}
    return out


BFSI_SCEN = {  # EPS/BV growth multiplier, ROE multiplier, multiple anchor
    "bear": {"growth_mult": 0.5, "roe_mult": 0.90, "anchor": "low", "pe_mult": 0.85},
    "base": {"growth_mult": 1.0, "roe_mult": 1.00, "anchor": "mid", "pe_mult": 1.00},
    "bull": {"growth_mult": 1.25, "roe_mult": 1.05, "anchor": "high", "pe_mult": 1.10},
}


def _bfsi_pb(c: CompanyData, shares_cr) -> Dict[str, Any]:
    """Banks/NBFCs: 1-year-forward value from (a) forward EPS x target P/E and (b) forward book x target P/B.
    Target P/E comes from the peer median in the card's table and the stock's own 5-year median where known;
    target P/B = target P/E x ROE (since P/B = P/E x ROE). Fair value = average of the two routes."""
    from .scoring import peer_median_pe
    a, q = c.annual, c.quote
    roes = []
    for i in range(1, min(4, len(a.net_profit))):
        np_ = a.net_profit[-i]; e1 = a.equity[-i]; e0 = a.equity[-i - 1] if len(a.equity) > i else None
        if None not in (np_, e1, e0) and (e1 + e0) > 0:
            roes.append(np_ / ((e1 + e0) / 2))
    roe = sum(roes) / len(roes) if roes else None
    eps_ttm = safe_div(q.price, q.pe_ttm) if q.pe_ttm and q.pe_ttm > 0 else None
    eg = cagr(a.eps[-4], a.eps[-1], 3) if len(a.eps) >= 4 else None
    bvg = cagr(a.equity[-4], a.equity[-1], 3) if len(a.equity) >= 4 else None
    peer_pe, _ = peer_median_pe(c)
    anchors = [x for x in (peer_pe, c.own_pe_median_5y) if x]
    if not anchors or (eps_ttm is None and (roe is None or q.book_value is None)):
        return {"method": "Forward P/E and P/B (banks and NBFCs)", "status": "Data Unavailable",
                "note": "Peer or own P/E, EPS, or book value is missing"}
    pe_lo, pe_mid, pe_hi = min(anchors), sum(anchors) / len(anchors), max(anchors)
    clamp = lambda g: min(max(g / 100, 0.0), GROWTH_CAP) if g is not None else 0.0
    out = {"method": "Forward P/E and forward P/B (banks and NBFCs), 1 year ahead", "status": "ok",
           "inputs": {"price": q.price, "pe_ttm": q.pe_ttm, "eps_ttm": round(eps_ttm, 2) if eps_ttm else None,
                      "eps_cagr_3y_pct": round(eg, 2) if eg is not None else None,
                      "book_value_per_share": q.book_value,
                      "book_cagr_3y_pct": round(bvg, 2) if bvg is not None else None,
                      "roe_3y_avg_pct": round(roe * 100, 2) if roe is not None else None,
                      "peer_median_pe": round(peer_pe, 2) if peer_pe else None,
                      "own_median_pe_5y": c.own_pe_median_5y},
           "assumptions_note": ("Fair value = average of two routes. P/E route: TTM EPS x (1 + EPS growth) x target P/E. "
                                "P/B route: book value x (1 + book growth) x target P/B, where target P/B = target P/E x ROE. "
                                "Growth = 3-year CAGR x 0.5 / 1.0 / 1.25 (bear/base/bull), capped at 0 to 25%. "
                                "Target P/E: bear = lowest anchor x 0.85, base = average of anchors, bull = highest x 1.10; "
                                "anchors are the peer median P/E from the table and the stock's own 5-year median P/E where known. "
                                "No cash-flow DCF, because a bank's cash flow is not meaningful."),
           "scenarios": {}}
    for name, sc in BFSI_SCEN.items():
        tpe = {"low": pe_lo, "mid": pe_mid, "high": pe_hi}[sc["anchor"]] * sc["pe_mult"]
        ge, gb = min(clamp(eg) * sc["growth_mult"], GROWTH_CAP), min(clamp(bvg) * sc["growth_mult"], GROWTH_CAP)
        r = roe * sc["roe_mult"] if roe is not None else None
        v_pe = eps_ttm * (1 + ge) * tpe if eps_ttm else None
        tpb = tpe * r if r is not None else None
        v_pb = q.book_value * (1 + gb) * tpb if (tpb is not None and q.book_value) else None
        vals = [x for x in (v_pe, v_pb) if x]
        fv = sum(vals) / len(vals)
        out["scenarios"][name] = {
            "target_pe": round(tpe, 2), "eps_growth_pct": round(ge * 100, 2), "book_growth_pct": round(gb * 100, 2),
            "roe_used_pct": round(r * 100, 2) if r is not None else None,
            "target_pb": round(tpb, 2) if tpb is not None else None,
            "value_pe_route": round(v_pe, 1) if v_pe else None, "value_pb_route": round(v_pb, 1) if v_pb else None,
            "fair_value_per_share": round(fv, 1), "upside_pct": round((fv / q.price - 1) * 100, 1)}
    return out
