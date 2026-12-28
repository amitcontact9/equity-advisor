"""Deterministic 100-point Indian Equity Scoring Engine (zero black box).

Every sub-score records: raw input value(s), formula, band table, points earned.
Missing-data rule: an unavailable sub-metric is excluded from its pillar's
denominator and the pillar is normalised proportionally:
    pillar_score = earned / available_max * pillar_max
If a whole pillar is unavailable it is excluded and the total is rescaled to 100.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from ..schema import CompanyData, BenchmarkData
from .indicators import cagr, sma, rsi_wilder, close_on_or_before, months_back, safe_div, med

UNAVAILABLE = "Data Unavailable"

VERDICTS = [(80, "Strong Accumulate"), (65, "Accumulate"), (50, "Hold"), (35, "Watchlist"), (0, "Avoid")]


def verdict_for(score: float) -> str:
    for cut, label in VERDICTS:
        if score >= cut:
            return label
    return "Avoid"


def _r(x, nd=2):
    return None if x is None else round(x, nd)


def sub(key: str, label: str, max_pts: float, value: Optional[float], unit: str, formula: str,
        inputs: Dict[str, Any], bands: List[str], points: Optional[float], note: str = "") -> Dict[str, Any]:
    ok = value is not None and points is not None
    return {
        "key": key, "label": label, "max": max_pts,
        "value": _r(value, 4) if ok else None, "unit": unit,
        "formula": formula, "inputs": inputs, "bands": bands,
        "points": float(points) if ok else None,
        "status": "ok" if ok else UNAVAILABLE,
        "note": note,
    }


def ladder(value: Optional[float], steps: List[tuple], default: float = 0.0) -> Optional[float]:
    """steps: [(threshold, points)] checked in order with value >= threshold."""
    if value is None:
        return None
    value = round(value, 6)          # avoid floating-point noise at band edges
    for thr, pts in steps:
        if value >= thr:
            return pts
    return default


def ladder_le(value: Optional[float], steps: List[tuple], default: float = 0.0) -> Optional[float]:
    """steps: [(threshold, points)] checked in order with value <= threshold."""
    if value is None:
        return None
    value = round(value, 6)
    for thr, pts in steps:
        if value <= thr:
            return pts
    return default


def _last(seq, k=1):
    return seq[-k] if seq and len(seq) >= k else None


# ---------------------------------------------------------------- pillar 1
def pillar_financial(c: CompanyData) -> List[Dict[str, Any]]:
    a = c.annual
    fy = _last(a.years)
    out = []
    if c.is_bfsi:
        np_t, np_p = _last(a.net_profit), _last(a.net_profit, 2)
        eq_t, eq_p = _last(a.equity), _last(a.equity, 2)
        ta_t, ta_p = _last(a.total_assets), _last(a.total_assets, 2)
        avg_eq = (eq_t + eq_p) / 2 if eq_t and eq_p else None
        avg_ta = (ta_t + ta_p) / 2 if ta_t and ta_p else None
        roe = safe_div(np_t, avg_eq)
        roe = roe * 100 if roe is not None else None
        out.append(sub("roe", "ROE (BFSI)", 10, roe, "%",
                       f"Net profit {fy} / average of {a.years[-2] if len(a.years) > 1 else '?'} and {fy} equity",
                       {"net_profit_cr": np_t, "equity_prev_cr": eq_p, "equity_latest_cr": eq_t},
                       [">=15%: 10", "12-14.9%: 6", "10-11.9%: 3", "<10%: 0"],
                       ladder(roe, [(15, 10), (12, 6), (10, 3)]),
                       "Rubric fixes the top band (>=15% = 10); lower bands are this app's documented assumption."))
        roa = safe_div(np_t, avg_ta)
        roa = roa * 100 if roa is not None else None
        out.append(sub("roa", "ROA (BFSI)", 8, roa, "%",
                       f"Net profit {fy} / average total assets",
                       {"net_profit_cr": np_t, "total_assets_prev_cr": ta_p, "total_assets_latest_cr": ta_t},
                       [">=1.5%: 8", "1.0-1.49%: 5", "0.7-0.99%: 2", "<0.7%: 0"],
                       ladder(roa, [(1.5, 8), (1.0, 5), (0.7, 2)]),
                       "Top band from rubric; lower bands are a documented assumption."))
        g = c.gnpa_pct
        out.append(sub("asset_quality", "Asset quality (Gross NPA %)", 7, g, "%",
                       "Gross NPA % as disclosed by the source (lower is better); capital adequacy shown for context",
                       {"gnpa_pct": g, "capital_adequacy_pct": c.car_pct},
                       ["<=1.5%: 7", "1.51-2.5%: 5", "2.51-4%: 2", ">4%: 0"],
                       ladder_le(g, [(1.5, 7), (2.5, 5), (4.0, 2)]),
                       "" if g is not None else "Not disclosed in free feed"))
        return out

    pbt, intr = _last(a.pbt), _last(a.interest)
    eq, debt = _last(a.equity), _last(a.borrowings)
    ebit = pbt + intr if pbt is not None and intr is not None else None
    cap = eq + debt if eq is not None and debt is not None else None
    roce = safe_div(ebit, cap)
    roce = roce * 100 if roce is not None else None
    out.append(sub("roce", "ROCE", 8, roce, "%",
                   f"(PBT + Interest) / (Equity + Borrowings), {fy} year-end",
                   {"pbt_cr": pbt, "interest_cr": intr, "equity_cr": eq, "borrowings_cr": debt},
                   [">=20%: 8", "15-19.9%: 6", "10-14.9%: 3", "<10%: 0"],
                   ladder(roce, [(20, 8), (15, 6), (10, 3)])))
    de = safe_div(debt, eq)
    if getattr(c, "utility", False):
        # Power/Utility override: regulated, asset-heavy businesses carry debt by design, so the
        # 7 points judge whether the debt is serviceable (interest cover and steady operating cash).
        icr_u = safe_div(ebit, intr)
        cfo3u = [x for x in a.cfo[-3:] if x is not None]
        pos = sum(1 for x in cfo3u if x > 0)
        stab = (min(cfo3u) / max(cfo3u)) if len(cfo3u) == 3 and max(cfo3u) > 0 else None
        pts_u = None
        if icr_u is not None and len(cfo3u) == 3:
            if icr_u >= 3 and pos == 3 and stab is not None and stab >= 0.5:
                pts_u = 7.0
            elif icr_u >= 2 and pos == 3:
                pts_u = 5.0
            elif icr_u >= 1.5 and pos >= 2:
                pts_u = 2.0
            else:
                pts_u = 0.0
        out.append(sub("de", "Debt serviceability (Power/Utility rule)", 7, icr_u, "x",
                       f"Interest cover (PBT + Interest) / Interest, {fy}, with 3 years of operating cash flow",
                       {"interest_cover_x": _r(icr_u), "cfo_3y_cr": a.cfo[-3:], "cfo_years_positive": pos,
                        "cfo_min_over_max": _r(stab), "debt_to_equity_info": _r(de)},
                       ["cover >=3x, OCF positive 3/3 and min/max >=0.5: 7", "cover >=2x and OCF positive 3/3: 5",
                        "cover >=1.5x and OCF positive 2/3: 2", "else: 0"], pts_u,
                       f"Power/Utility override replaces the D/E bands (D/E {de:.2f}x shown for reference); "
                       "bands below the rubric are this app's documented assumption." if de is not None else
                       "Power/Utility override replaces the D/E bands."))
    else:
        out.append(sub("de", "Debt / Equity", 7, de, "x", f"Borrowings / Equity, {fy}",
                       {"borrowings_cr": debt, "equity_cr": eq},
                       ["<=0.25: 7", "0.26-0.60: 5", "0.61-1.0: 2", ">1.0: 0"],
                       ladder_le(de, [(0.25, 7), (0.60, 5), (1.0, 2)])))
    cfo3, pat3 = a.cfo[-3:], a.net_profit[-3:]
    ratio = None
    if len(cfo3) == 3 and len(pat3) == 3 and None not in cfo3 and None not in pat3 and sum(pat3) > 0:
        ratio = sum(cfo3) / sum(pat3)
    out.append(sub("cfo_pat", "3Y CFO / PAT", 5, ratio, "x",
                   f"Sum of cash from operations / sum of net profit, {a.years[-3] if len(a.years) >= 3 else '?'} to {fy}",
                   {"cfo_cr": cfo3, "pat_cr": pat3},
                   [">=1.0: 5", "0.80-0.99: 3", "0.60-0.79: 1", "<0.60: 0"],
                   ladder(ratio, [(1.0, 5), (0.8, 3), (0.6, 1)])))
    debt_free = (debt is not None and eq and debt / eq < 0.01) or intr == 0
    cov = safe_div(ebit, intr)
    pts = 5.0 if debt_free else ladder(cov, [(8, 5), (4, 3), (2, 1)])
    out.append(sub("icr", "Interest coverage", 5, cov if cov is not None else (0.0 if debt_free else None), "x",
                   f"(PBT + Interest) / Interest, {fy}; debt-free (D/E < 0.01) scores full",
                   {"pbt_cr": pbt, "interest_cr": intr, "debt_free": bool(debt_free)},
                   [">=8x or debt-free: 5", "4-7.9x: 3", "2-3.9x: 1", "<2x: 0"], pts))
    return out


# ---------------------------------------------------------------- pillar 2
def _margin_series(c: CompanyData):
    a = c.annual
    if c.is_bfsi:
        num, label = a.net_profit, "Net profit margin (NP / Revenue)"
    else:
        num, label = a.operating_profit, "Operating margin (Operating profit / Sales)"
    m = [safe_div(n, s) * 100 if safe_div(n, s) is not None else None for n, s in zip(num, a.sales)]
    return m, label


def pillar_growth(c: CompanyData) -> List[Dict[str, Any]]:
    a = c.annual
    out = []
    s0, s3 = (a.sales[-4], a.sales[-1]) if len(a.sales) >= 4 else (None, None)
    g = cagr(s0, s3, 3)
    out.append(sub("rev_cagr", "3Y Revenue CAGR", 10, g, "%",
                   f"(Sales {a.years[-1]} / Sales {a.years[-4] if len(a.years) >= 4 else '?'})^(1/3) - 1",
                   {"sales_start_cr": s0, "sales_end_cr": s3},
                   [">=20%: 10", "14-19.9%: 7", "8-13.9%: 4", "<8%: 0"],
                   ladder(g, [(20, 10), (14, 7), (8, 4)])))
    p0, p3 = (a.net_profit[-4], a.net_profit[-1]) if len(a.net_profit) >= 4 else (None, None)
    pg = cagr(p0, p3, 3)
    out.append(sub("pat_cagr", "3Y PAT CAGR", 10, pg, "%",
                   f"(Net profit {a.years[-1]} / Net profit {a.years[-4] if len(a.years) >= 4 else '?'})^(1/3) - 1",
                   {"pat_start_cr": p0, "pat_end_cr": p3},
                   [">=22%: 10", "15-21.9%: 7", "10-14.9%: 4", "<10%: 0"],
                   ladder(pg, [(22, 10), (15, 7), (10, 4)]),
                   "" if pg is not None else "CAGR undefined (missing or loss-making base year)"))
    m, mlabel = _margin_series(c)
    exp = None
    if len(m) >= 4 and None not in m[-4:]:
        exp = (m[-1] - sum(m[-4:-1]) / 3) * 100  # bps
    out.append(sub("margin_exp", "Margin expansion vs 3Y average", 5, exp, "bps",
                   f"{mlabel}: {a.years[-1]} minus average of the 3 prior years, in basis points",
                   {"margins_pct": [_r(x) for x in m[-4:]], "years": a.years[-4:]},
                   [">=+150 bps: 5", "-50 to +149 bps: 3", "<-50 bps: 0"],
                   ladder(exp, [(150, 5), (-50, 3)])))
    return out


# ---------------------------------------------------------------- pillar 3
def peer_median_pe(c: CompanyData):
    """Median P/E of exactly the peers shown in the card's peer table, the stock itself excluded."""
    pes = [p.pe for p in c.peers if not p.is_self and p.pe is not None and p.pe > 0]
    names = [p.name for p in c.peers if not p.is_self and p.pe is not None and p.pe > 0]
    if not pes:
        return None, "no peer P/E available"
    return med(pes), f"median P/E of the {len(pes)} peers in the table ({', '.join(names)}), the stock itself excluded"


def pillar_valuation(c: CompanyData) -> List[Dict[str, Any]]:
    a, q = c.annual, c.quote
    out = []
    e0, e3 = (a.eps[-4], a.eps[-1]) if len(a.eps) >= 4 else (None, None)
    eg = cagr(e0, e3, 3)
    peg = safe_div(q.pe_ttm, eg) if eg is not None else None
    if eg is not None and eg <= 0:
        peg = -1.0
    pts = None
    if q.pe_ttm is not None and e0 is not None and e3 is not None:
        if peg is None or peg <= 0:
            pts, peg_val = 0.0, (peg if peg is not None else -1.0)
        else:
            pts, peg_val = ladder_le(peg, [(1.0, 8), (1.5, 6), (2.0, 3)]), peg
    else:
        peg_val = None
    out.append(sub("peg", "PEG (TTM PE / 3Y EPS CAGR)", 8, peg_val, "x",
                   f"TTM PE / EPS CAGR % ({a.years[-4] if len(a.years) >= 4 else '?'} to {a.years[-1] if a.years else '?'})",
                   {"pe_ttm": q.pe_ttm, "eps_start": e0, "eps_end": e3, "eps_cagr_pct": _r(eg)},
                   ["0-1.0: 8", "1.01-1.50: 6", "1.51-2.0: 3", ">2.0 or <=0: 0"], pts,
                   "PEG <= 0 (falling EPS) scores 0" if peg_val is not None and peg_val <= 0 else ""))
    pm, pnote = peer_median_pe(c)
    bands_rel = ["<=0.85x: 7", "0.86-1.10x: 5", "1.11-1.30x: 2", ">1.30x: 0"]
    steps_rel = [(0.85, 7), (1.10, 5), (1.30, 2)]
    if c.conglomerate:
        # Conglomerate / SOTP override: listed "peers" cover one segment only, so the
        # group is benchmarked against its own 5-year median PE instead.
        own = c.own_pe_median_5y
        rel = safe_div(q.pe_ttm, own)
        peer_rel = safe_div(q.pe_ttm, pm)
        peer_pts = ladder_le(peer_rel, steps_rel)
        note = ("Conglomerate / SOTP override: benchmarked against its own 5-year median PE because the listed "
                f"peers cover only one business. The peer median ({_r(pm, 1)}x, {pnote}) would have given "
                f"{_r(peer_rel)}x and {peer_pts if peer_pts is not None else 'no'} points.")
        if own is None:
            note = "Conglomerate / SOTP override: own 5-year median PE is not available in this feed"
        out.append(sub("pe_rel", "PE vs own 5-year median (conglomerate)", 7, rel, "x",
                       f"TTM PE / own 5-year median PE ({c.own_pe_median_note or 'not available'})",
                       {"pe_ttm": q.pe_ttm, "own_pe_median_5y": own,
                        "peer_median_pe_not_used": pm, "peer_relative_not_used": _r(peer_rel)},
                       bands_rel, ladder_le(rel, steps_rel), note))
    else:
        rel = safe_div(q.pe_ttm, pm)
        out.append(sub("pe_rel", "PE vs peer median", 7, rel, "x", f"TTM PE / peer median PE ({pnote})",
                       {"pe_ttm": q.pe_ttm, "peer_median_pe": pm}, bands_rel, ladder_le(rel, steps_rel)))
    if c.is_bfsi:
        out.append(sub("pb_rel", "P/B vs 5Y median (BFSI)", 5, None, "x",
                       "Current P/B / 5-year median P/B", {"pb_now": safe_div(q.price, q.book_value)},
                       ["<=0.85x: 5", "0.86-1.10x: 3", "1.11-1.30x: 1", ">1.30x: 0"], None,
                       "5-year P/B history is not in the free feed"))
    else:
        fcf = _last(a.fcf)
        y = safe_div(fcf, q.market_cap_cr)
        y = y * 100 if y is not None else None
        out.append(sub("fcf_yield", "FCF yield", 5, y, "%", f"Free cash flow {a.years[-1] if a.years else '?'} / market cap",
                       {"fcf_cr": fcf, "market_cap_cr": q.market_cap_cr},
                       [">=4%: 5", "2-3.9%: 3", "0.5-1.9%: 1", "<0.5% (incl. <=0): 0"],
                       ladder(y, [(4, 5), (2, 3), (0.5, 1)])))
    return out


# ---------------------------------------------------------------- pillar 4
def pillar_moat(c: CompanyData) -> List[Dict[str, Any]]:
    a = c.annual
    out = []
    own = safe_div(c.qtr_net_profit, c.qtr_sales)
    peer_m = med([safe_div(p.np_qtr_cr, p.sales_qtr_cr) for p in c.peers if not p.is_self])
    spread = (own - peer_m) * 10000 if own is not None and peer_m is not None else None
    if c.conglomerate:
        out.append(sub("margin_spread", "Margin spread vs peer median", 6, None, "bps",
                       "Latest-quarter net margin minus median of listed peers' net margin",
                       {"own_margin_pct": _r(own * 100 if own is not None else None),
                        "peer_median_margin_pct_not_used": _r(peer_m * 100 if peer_m is not None else None),
                        "peers_listed": [p.name for p in c.peers if not p.is_self]},
                       [">=+300 bps: 6", "0 to +299 bps: 4", "<0 bps: 1"], None,
                       "Conglomerate / SOTP override: the listed peers run one business each, so a group-level "
                       "margin comparison is not like-for-like. Excluded and the pillar is normalised."))
    else:
        out.append(sub("margin_spread", "Margin spread vs peer median", 6, spread, "bps",
                       "Latest-quarter net margin (NP / Sales) minus median of listed peers' latest-quarter net margin",
                       {"own_np_qtr_cr": c.qtr_net_profit, "own_sales_qtr_cr": c.qtr_sales,
                        "own_margin_pct": _r(own * 100 if own is not None else None),
                        "peer_median_margin_pct": _r(peer_m * 100 if peer_m is not None else None),
                        "peers_used": [p.name for p in c.peers if not p.is_self]},
                       [">=+300 bps: 6", "0 to +299 bps: 4", "<0 bps: 1"],
                       ladder(spread, [(300, 6), (0, 4)], default=1)))
    if c.rnd_pct_sales is not None:
        r = c.rnd_pct_sales
        out.append(sub("innovation", "Innovation / reinvestment signal", 5, r, "% of sales",
                       "Disclosed R&D spend as % of sales",
                       {"rnd_pct_sales": r},
                       [">=5%: 5", "3-4.9%: 4", "1-2.9%: 3", ">0-0.9%: 2", "0: 1"],
                       ladder(r, [(5, 5), (3, 4), (1, 3), (0.0001, 2)], default=1)))
    else:
        gb = [f + w if f is not None and w is not None else None for f, w in zip(a.fixed_assets, a.cwip)]
        g = cagr(gb[-4], gb[-1], 3) if len(gb) >= 4 else None
        out.append(sub("innovation", "Innovation / reinvestment signal", 5, g, "%",
                       "R&D not in free feed; proxy = 3Y CAGR of gross block (fixed assets + capital work in progress)",
                       {"gross_block_start_cr": gb[-4] if len(gb) >= 4 else None, "gross_block_end_cr": gb[-1] if gb else None},
                       [">=15%: 5", "10-14.9%: 4", "5-9.9%: 3", "0-4.9%: 2", "<0%: 1"],
                       ladder(g, [(15, 5), (10, 4), (5, 3), (0, 2)], default=1),
                       "Capex proxy: R&D breakup not disclosed in free feed"))
    out.append(sub("pledge", "Promoter pledge", 2, c.pledge_pct, "%", "Pledged promoter shares as % of promoter holding",
                   {"pledge_pct": c.pledge_pct}, ["0%: 2", "<=5%: 1", ">5%: 0"],
                   ladder_le(c.pledge_pct, [(0, 2), (5, 1)]), "Not disclosed in free feed" if c.pledge_pct is None else ""))
    pp = c.promoter_pct
    chg = None
    note = ""
    if pp and len(pp) >= 5 and pp[-1] is not None and pp[-5] is not None:
        chg = pp[-1] - pp[-5]
    elif not pp:
        note = "No promoter group reported (widely held company)"
    out.append(sub("holding", "Promoter holding stability", 2, chg, "pp",
                   "Promoter holding: latest quarter minus 4 quarters earlier (percentage points)",
                   {"quarters": c.promoter_quarters[-5:] if pp else [], "promoter_pct": pp[-5:] if pp else []},
                   [">=-1.0 pp: 2", "-1.01 to -3.0 pp: 1", "<-3.0 pp: 0"],
                   ladder(chg, [(-1.0, 2), (-3.0, 1)]), note))
    return out


# ---------------------------------------------------------------- pillar 5
def momentum_inputs(c: CompanyData, bench: Optional[BenchmarkData]):
    cl, dt = c.price_close, c.price_dates
    price = cl[-1] if cl else None
    d50, d200 = sma(cl, 50), sma(cl, 200)
    rsi = rsi_wilder(cl, 14)
    rs = s6 = n6 = None
    detail = {}
    if dt and bench and bench.dates:
        tgt = months_back(dt[-1], 182)
        a = close_on_or_before(dt, cl, tgt)
        b = close_on_or_before(bench.dates, bench.close, tgt)
        if a and b:
            s6 = (cl[-1] / a[1] - 1) * 100
            n6 = (bench.close[-1] / b[1] - 1) * 100
            rs = s6 - n6
            detail = {"stock_from": a, "stock_to": (dt[-1], cl[-1]), "nifty_from": b,
                      "nifty_to": (bench.dates[-1], bench.close[-1])}
    return {"price": price, "dma50": d50, "dma200": d200, "rsi14": rsi, "ret6m": s6,
            "nifty6m": n6, "rs6m": rs, "rs_detail": detail, "n_closes": len(cl),
            "last_date": dt[-1] if dt else None}


def pillar_momentum(c: CompanyData, bench: Optional[BenchmarkData]) -> List[Dict[str, Any]]:
    m = momentum_inputs(c, bench)
    out = []
    p, d50, d200 = m["price"], m["dma50"], m["dma200"]
    pts, state = None, None
    if p is not None and d50 is not None and d200 is not None:
        if p > d50 > d200:
            pts, state = 6.0, 2
        elif p > d200:
            pts, state = 3.0, 1
        else:
            pts, state = 0.0, 0
    out.append(sub("dma", "Moving averages", 6, None if state is None else float(state), "state",
                   "Last close vs simple 50-day and 200-day averages of daily closes",
                   {"last_close": p, "dma50": _r(d50), "dma200": _r(d200), "closes_used": m["n_closes"],
                    "as_of": m["last_date"]},
                   ["Price > 50 DMA > 200 DMA: 6", "Price > 200 DMA: 3", "else: 0"], pts,
                   "" if d200 is not None else "Fewer than 200 daily closes available"))
    out.append(sub("rs6m", "6M relative strength vs Nifty 50", 5, m["rs6m"], "pp",
                   "6-month stock return minus 6-month Nifty 50 return (close on/before the date 182 days ago)",
                   {"stock_6m_return_pct": _r(m["ret6m"]), "nifty_6m_return_pct": _r(m["nifty6m"]),
                    **{k: v for k, v in m["rs_detail"].items()}},
                   [">=+10%: 5", "0 to +9.9%: 3", "<0%: 0"],
                   ladder(m["rs6m"], [(10, 5), (0, 3)])))
    r = m["rsi14"]
    rp = None
    if r is not None:
        if 50 <= r <= 68:
            rp = 4.0
        elif 40 <= r < 50 or 68 < r <= 75:
            rp = 2.0
        else:
            rp = 0.0
    out.append(sub("rsi", "RSI (14)", 4, r, "", "Wilder RSI(14) on daily closes",
                   {"closes_used": m["n_closes"], "as_of": m["last_date"]},
                   ["50-68: 4", "40-49 or 69-75: 2", ">75 or <40: 0"], rp))
    return out


PILLARS = [
    ("financial", "Financial Health & Forensics", 25, pillar_financial),
    ("growth", "Growth & Earnings Trajectory", 25, pillar_growth),
    ("valuation", "Valuation & Margin of Safety", 20, pillar_valuation),
    ("moat", "Economic Moat & Innovation", 15, pillar_moat),
    ("momentum", "Momentum & Market Structure", 15, None),
]


def score_company(c: CompanyData, bench: Optional[BenchmarkData]) -> Dict[str, Any]:
    pillars = []
    for key, label, pmax, fn in PILLARS:
        subs = pillar_momentum(c, bench) if key == "momentum" else fn(c)
        avail = [s for s in subs if s["status"] == "ok"]
        avail_max = sum(s["max"] for s in avail)
        earned = sum(s["points"] for s in avail)
        nominal = sum(s["max"] for s in subs)
        assert abs(nominal - pmax) < 1e-9, f"{key} sub-metric max {nominal} != {pmax}"
        score = earned / avail_max * pmax if avail_max > 0 else None
        pillars.append({
            "key": key, "label": label, "max": pmax, "earned_raw": earned,
            "available_max": avail_max, "score": _r(score),
            "normalised": avail_max < pmax and avail_max > 0,
            "formula": f"{earned:g} earned / {avail_max:g} available x {pmax}" if avail_max else UNAVAILABLE,
            "subs": subs,
        })
    usable = [p for p in pillars if p["score"] is not None]
    usable_max = sum(p["max"] for p in usable)
    raw_total = sum(p["score"] for p in usable)
    total = raw_total / usable_max * 100 if usable_max else 0.0
    n_all = sum(len(p["subs"]) for p in pillars)
    n_ok = sum(1 for p in pillars for s in p["subs"] if s["status"] == "ok")
    return {
        "total": _r(total, 1), "verdict": verdict_for(total), "pillars": pillars,
        "coverage": {"sub_metrics_available": n_ok, "sub_metrics_total": n_all,
                     "points_covered": sum(p["available_max"] for p in pillars)},
        "total_formula": ("sum of pillar scores" if usable_max == 100 else
                          f"sum of available pillar scores / {usable_max} x 100 (a whole pillar was unavailable)"),
    }
