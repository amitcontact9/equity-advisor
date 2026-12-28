"""Client-facing story layer: the "3-second verdict", the layman's ratio
translator and the Conglomerate / SOTP lens.

Every sentence here is assembled from a computed number in the score or from
sourced text in the capture. Nothing is free-written, and a missing number is
shown as "Data Unavailable" rather than guessed.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..schema import CompanyData

PILLAR_PLAIN = {
    "financial": "financial health",
    "growth": "growth",
    "valuation": "valuation",
    "moat": "competitive moat",
    "momentum": "price momentum",
}

STANCE_LINE = {
    "Strong Accumulate": "The numbers support building a position steadily.",
    "Accumulate": "The numbers support adding gradually, in parts.",
    "Hold": "The numbers support holding, not adding aggressively.",
    "Watchlist": "The numbers say watch and wait for a better entry or better results.",
    "Avoid": "The numbers say stay away for now.",
}


def _subs(score: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {s["key"]: s for p in score["pillars"] for s in p["subs"]}


def _val(subs, key) -> Optional[float]:
    s = subs.get(key)
    return s["value"] if s and s["status"] == "ok" else None


def _status(subs, key) -> str:
    """good / watch / weak from points earned vs max; na when unavailable."""
    s = subs.get(key)
    if not s or s["status"] != "ok" or not s["max"]:
        return "na"
    r = s["points"] / s["max"]
    return "good" if r >= 0.7 else ("watch" if r >= 0.35 else "weak")


def _rupees(x: float) -> str:
    return f"₹{x:,.0f}" if abs(x) >= 10 else f"₹{x:,.1f}"


# ------------------------------------------------------------------ verdict
def why_consider(c: CompanyData, score: Dict[str, Any], outlook: Dict[str, List[str]]) -> Dict[str, Any]:
    usable = [p for p in score["pillars"] if p["score"] is not None and p["max"]]
    ranked = sorted(usable, key=lambda p: p["score"] / p["max"], reverse=True)
    strong = [p for p in ranked if p["score"] / p["max"] >= 0.6][:2]
    weak = [p for p in reversed(ranked) if p["score"] / p["max"] < 0.4][:2]
    s1 = ""
    if strong:
        names = " and ".join(PILLAR_PLAIN[p["key"]] for p in strong)
        pts = ", ".join(f"{p['score']:.0f}/{p['max']:.0f}" for p in strong)
        s1 = f"{c.name} scores best on {names} ({pts})."
    else:
        s1 = f"{c.name} does not score strongly on any of the five pillars right now."
    s2 = ""
    if weak:
        names = " and ".join(PILLAR_PLAIN[p["key"]] for p in weak)
        pts = ", ".join(f"{p['score']:.0f}/{p['max']:.0f}" for p in weak)
        s2 = f"It is held back by {names} ({pts})."
    s3 = STANCE_LINE.get(score["verdict"], "")
    g = score.get("guardrail") or {}
    if g.get("applied"):
        s3 = (f"The score alone would say {score['verdict_from_score']}, but the price is already well above what the "
              f"model thinks the business is worth ({g['base_upside_pct']:+.0f}%), so it is capped at Hold: "
              "a good business, just not cheap right now.")
    risk = outlook.get("risks", [])
    words = {"financial": ("Debt", "operating cash"), "growth": ("Revenue", "Profit", "Margin"),
             "valuation": ("PE", "PEG", "Trades", "Free cash"), "momentum": ("return", "RSI", "Nifty"), "moat": ()}
    key_risk = None
    for p in reversed(ranked):  # the risk tied to the weakest pillar comes first
        key_risk = next((r for r in risk if any(w in r for w in words.get(p["key"], ()))), None)
        if key_risk:
            break
    key_risk = key_risk or (risk[0] if risk else "No single red flag stands out in the scored numbers.")
    return {"sentences": [x for x in (s1, s2, s3) if x], "key_risk": key_risk,
            "basis": "Built from the pillar scores and the scored risks; no free-written opinion."}


# ------------------------------------------------------------ ratio translator
def ratio_cards(c: CompanyData, score: Dict[str, Any]) -> List[Dict[str, Any]]:
    subs = _subs(score)
    a = c.annual
    cards: List[Dict[str, Any]] = []

    def card(key, label, value, unit, status, line, tip, source_key):
        cards.append({"key": key, "label": label, "value": value, "unit": unit, "status": status,
                      "line": line if value is not None else "Data Unavailable in the free feed",
                      "tip": tip, "source_sub": source_key})

    if c.is_bfsi:
        roe = _val(subs, "roe")
        card("roe", "Return on equity", roe, "%", _status(subs, "roe"),
             f"Earns {_rupees(roe)} a year for every ₹100 of shareholders' money" if roe is not None else "",
             "Return on equity: think of the bank as a shop. For every ₹100 the owners put in, this is the profit it makes in a year.",
             "roe")
        roa = _val(subs, "roa")
        card("roa", "Return on assets", roa, "%", _status(subs, "roa"),
             f"Earns {_rupees(roa)} for every ₹100 of loans and investments it holds" if roa is not None else "",
             "Return on assets: profit for every ₹100 of loans and investments the bank holds. For a bank, ₹1.50 or more is strong.",
             "roa")
        g = _val(subs, "asset_quality")
        card("gnpa", "Bad loans (Gross NPA)", g, "%", _status(subs, "asset_quality"),
             f"About {_rupees(g)} of every ₹100 lent is not being repaid on time" if g is not None else "",
             "Gross NPA: loans where repayment has stopped. Lower is safer." +
             (f" Capital adequacy is {c.car_pct:.2f}%." if c.car_pct is not None else ""),
             "asset_quality")
    else:
        roce = _val(subs, "roce")
        card("roce", "Return on capital (ROCE)", roce, "%", _status(subs, "roce"),
             f"Earns {_rupees(roce)} for every ₹100 invested in the business" if roce is not None else "",
             "Return on capital: think of the company as a shop. For every ₹100 put into it, owners' money plus loans, this is the yearly profit before interest and tax. ₹20 or more is excellent.",
             "roce")
        de = _val(subs, "de")
        if c.utility:
            dei = subs["de"]["inputs"].get("debt_to_equity_info")
            card("de", "Debt serviceability", de, "x", _status(subs, "de"),
                 (f"Operating profit covers its interest bill {de:.1f} times"
                  + (f"; debt is {dei:.2f}x equity, judged by the utility rule" if dei is not None else ""))
                 if de is not None else "",
                 "Power/Utility rule: utilities borrow to build plants, so this card judges whether the debt is "
                 "comfortably serviced (interest cover and steady operating cash), not its size.", "de")
        else:
            card("de", "Debt to equity", de, "x", _status(subs, "de"),
                 f"Owes {_rupees(de * 100)} of debt for every ₹100 of shareholders' money" if de is not None else "",
             "Debt to own money: how many rupees are borrowed for every ₹1 of the owners' own money. Below 0.25 is very safe; above 1 means more loans than own money.",
             "de")
        cp = _val(subs, "cfo_pat")
        card("cash_quality", "Cash flow quality", cp, "x", _status(subs, "cfo_pat"),
             f"Turned {_rupees(cp * 100)} of cash out of every ₹100 of reported profit over 3 years" if cp is not None else "",
             "Does the profit arrive as real cash? Cash actually collected from the business divided by profit on paper, over 3 years. 1.0 or more means every ₹1 of profit came in as ₹1 of cash.",
             "cfo_pat")

    rel_sub = subs.get("pe_rel")
    rel = _val(subs, "pe_rel")
    vs = "its own 5-year average" if c.conglomerate else "similar listed companies"
    if rel is not None:
        diff = (rel - 1) * 100
        word = "more" if diff > 0 else "less"
        line = f"Costs {abs(diff):.0f}% {word} than {vs} for each rupee of profit"
    else:
        line = ""
    card("pe_rel", "P/E vs peers" if not c.conglomerate else "P/E vs own history", rel, "x", _status(subs, "pe_rel"),
         line, "P/E: how many years of today's profit you pay for when you buy a share. Comparing it with " + vs +
         " shows whether you are paying more or less than usual.", "pe_rel")

    peg = _val(subs, "peg")
    if peg is not None and peg > 0:
        pl = f"Price is {peg:.1f}x its profit growth rate; 1 or less is cheap for the growth"
    elif peg is not None:
        pl = "Earnings per share fell over 3 years, so growth does not support the price"
    else:
        pl = ""
    card("peg", "PEG ratio", peg, "x", _status(subs, "peg"), pl,
         "Price for the growth: the P/E (years of profit you pay for) divided by how fast profit per share grows each year. Around 1 or less is fair.", "peg")

    if c.is_bfsi:
        _bank_margin_card(c, card)
        pg = _val(subs, "pat_cagr")
        card("pat_cagr", "3-year profit growth", pg, "%", _status(subs, "pat_cagr"),
             (f"Profit grew {pg:.1f}% a year over the last 3 years" if pg >= 0 else
              f"Profit shrank {abs(pg):.1f}% a year over the last 3 years") if pg is not None else "",
             "How fast yearly profit grew, as an average yearly rate over the last 3 years. 22% or more earns full marks.",
             "pat_cagr")
        return cards
    m = None
    if a.sales and a.sales[-1]:
        num = a.operating_profit[-1]
        if num is not None:
            m = num / a.sales[-1] * 100
    label = "Operating margin (latest year)"
    me = _val(subs, "margin_exp")
    trend = ""
    if me is not None:
        trend = " (widening)" if me >= 150 else (" (shrinking)" if me < -50 else " (steady)")
    card("margin", label, round(m, 2) if m is not None else None, "%", _status(subs, "margin_exp"),
         (f"Keeps {_rupees(m)} as {'profit' if c.is_bfsi else 'operating profit'} from every ₹100 of "
          f"{'revenue' if c.is_bfsi else 'sales'}{trend}") if m is not None else "",
         ("Net profit as a share of revenue" if c.is_bfsi else "Money left from every ₹100 of sales after running costs, before interest, wear and tear of machines, and tax") +
         f", {a.years[-1] if a.years else ''}. The colour shows whether this is rising or falling against its own 3-year average.", "margin_exp")

    pg = _val(subs, "pat_cagr")
    card("pat_cagr", "3-year profit growth", pg, "%", _status(subs, "pat_cagr"),
         (f"Profit grew {pg:.1f}% a year over the last 3 years" if pg >= 0 else
          f"Profit shrank {abs(pg):.1f}% a year over the last 3 years") if pg is not None else "",
         "How fast yearly profit grew, as an average yearly rate over the last 3 years. 22% or more earns full marks.", "pat_cagr")
    return cards


def _bank_margin_card(c: CompanyData, card) -> None:
    """Net margin of the latest quarter, the same figure as its row in the peer table, judged against those peers."""
    def m(p):
        return p.np_qtr_cr / p.sales_qtr_cr * 100 if p.np_qtr_cr is not None and p.sales_qtr_cr else None
    own = next((m(p) for p in c.peers if p.is_self), None)
    others = sorted(x for x in (m(p) for p in c.peers if not p.is_self) if x is not None)
    if own is None or not others:
        card("margin", "Net profit margin (latest quarter)", None, "%", "na", "",
             "Net profit as a share of revenue in the latest quarter, compared with the peers in the table.", "margin_exp")
        return
    medm = others[len(others) // 2] if len(others) % 2 else (others[len(others) // 2 - 1] + others[len(others) // 2]) / 2
    rank = 1 + sum(1 for x in others if x > own)
    status = "good" if own >= medm else ("watch" if own >= 0.8 * medm else "weak")
    pos = "the highest" if rank == 1 else f"number {rank}"
    card("margin", "Net profit margin (latest quarter)", round(own, 2), "%", status,
         f"Keeps {_rupees(own)} as profit from every ₹100 of revenue, {pos} of the {len(others) + 1} banks in the table "
         f"(their middle value is {medm:.1f}%)",
         "Net profit as a share of revenue in the latest quarter, the same figure as in the peer table. Green when it is "
         "at or above the middle of its peers, amber when within 80% of it, red below that.", "peer_table")


# --------------------------------------------------------- conglomerate lens
def conglomerate_lens(c: CompanyData, score: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not c.conglomerate:
        return None
    subs = _subs(score)
    rel = subs.get("pe_rel", {})
    inp = rel.get("inputs", {})
    pm, own = inp.get("peer_median_pe_not_used"), inp.get("own_pe_median_5y")
    why = []
    if c.quote.pe_ttm is not None and pm is not None:
        r = c.quote.pe_ttm / pm if pm else None
        tail = ("which would wrongly mark the group as expensive" if r and r > 1.15 else
                "which would wrongly make the group look cheap" if r and r < 0.85 else
                "close today, but a single-business median still does not describe the group")
        why.append(f"Listed 'peers' run one business each: their median P/E is {pm:.1f}x against "
                   f"{c.quote.pe_ttm:.1f}x here, {tail}.")
    if own is not None and c.quote.pe_ttm is not None:
        why.append(f"So valuation is judged against its own 5-year median P/E of {own:.1f}x "
                   f"({c.quote.pe_ttm / own:.2f}x today), and the peer margin comparison is left out.")
    gb = subs.get("innovation", {})
    if gb.get("status") == "ok" and "gross block" in gb.get("formula", "") and gb["value"] is not None:
        if gb["value"] >= 0:
            why.append(f"Capex cycle: gross block (plant plus work in progress) grew {gb['value']:.1f}% a year over "
                       "3 years, and new capacity takes time to show up in returns.")
        else:
            why.append(f"Gross block (plant plus work in progress) fell {abs(gb['value']):.1f}% a year over 3 years "
                       "on the consolidated books, so the capex signal is weak here.")
    why.append("Consolidated ratios blend very different businesses, so treat ROCE, debt and margins as a "
               "group average rather than a weakness of each business.")
    return {"badge": "Conglomerate / SOTP Lens", "segments": c.segments[:3],
            "segment_note": c.segment_note, "segment_source": c.segment_source, "why": why}


# ------------------------------------------------------------ buy / wait signal
def signal(score: Dict[str, Any], forensic: Dict[str, Any]) -> Dict[str, Any]:
    """A plain Buy / Wait / Don't buy research signal, by a fixed rule on top of the verdict.

    Strong Accumulate or Accumulate -> Buy, unless a forensic red flag fires or timing is poor
    (momentum or valuation pillar below 40% of its points), which turns it into Wait.
    Hold or Watchlist -> Wait. Avoid -> Don't buy.
    """
    v = score["verdict"]
    pil = {p["key"]: p for p in score["pillars"]}

    def weak(k):
        p = pil.get(k)
        return p is not None and p["score"] is not None and p["score"] / p["max"] < 0.4

    rule = ("Rule: Strong Accumulate or Accumulate = Buy, moved to Wait if a forensic red flag fires "
            "or momentum or valuation is below 40% of its points; Hold or Watchlist = Wait; Avoid = Don't buy.")
    if v in ("Strong Accumulate", "Accumulate"):
        why = []
        if forensic.get("flags"):
            why.append("a forensic red flag fired (" + forensic["flags"][0]["check"].lower() + ")")
        if weak("momentum"):
            p = pil["momentum"]
            why.append(f"price momentum is weak ({p['score']:.0f}/{p['max']})")
        if weak("valuation"):
            p = pil["valuation"]
            why.append(f"valuation is stretched ({p['score']:.0f}/{p['max']})")
        if why:
            return {"action": "Wait", "reason": f"{v} on quality, but wait because " + " and ".join(why) + ".", "rule": rule}
        return {"action": "Buy", "reason": f"{v} at {score['total']:.0f}/100 with no red flag and no timing warning.", "rule": rule}
    if v == "Avoid":
        return {"action": "Don't buy", "reason": f"Avoid at {score['total']:.0f}/100, below the 35-point line.", "rule": rule}
    return {"action": "Wait", "reason": f"{v} at {score['total']:.0f}/100: not strong enough to add now.", "rule": rule}
