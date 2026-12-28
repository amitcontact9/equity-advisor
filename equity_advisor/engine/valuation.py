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


def _bfsi_pb(c: CompanyData, shares_cr) -> Dict[str, Any]:
    a, q = c.annual, c.quote
    roes = []
    for i in range(1, min(4, len(a.net_profit))):
        np_ = a.net_profit[-i]; e1 = a.equity[-i]; e0 = a.equity[-i - 1] if len(a.equity) > i else None
        if None not in (np_, e1, e0):
            roes.append(np_ / ((e1 + e0) / 2))
    if not roes or q.book_value is None:
        return {"method": "Justified P/B", "status": "Data Unavailable", "note": "ROE history or book value missing"}
    roe = sum(roes) / len(roes)
    sc = {"bear": (0.90, 0.13, 0.06), "base": (1.00, 0.125, 0.07), "bull": (1.05, 0.12, 0.08)}
    out = {"method": "Justified P/B = (ROE - g) / (Ke - g), applied to book value per share", "status": "ok",
           "inputs": {"roe_3y_avg_pct": round(roe * 100, 2), "book_value_per_share": q.book_value, "price": q.price},
           "assumptions_note": "ROE = 3-year average on average equity. Bear/Base/Bull scale ROE by 0.90/1.00/1.05.",
           "scenarios": {}}
    for name, (mult, ke, g) in sc.items():
        r = roe * mult
        pb = (r - g) / (ke - g) if ke > g else None
        fv = pb * q.book_value if pb is not None else None
        out["scenarios"][name] = {"roe_used_pct": round(r * 100, 2), "cost_of_equity_pct": ke * 100,
                                  "growth_pct": g * 100, "justified_pb": round(pb, 2) if pb else None,
                                  "fair_value_per_share": round(fv, 1) if fv else None,
                                  "upside_pct": round((fv / q.price - 1) * 100, 1) if fv else None}
    return out
