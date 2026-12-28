"""Rule-based plain-English text. Every sentence is generated from a computed
number or from source text; nothing is free-written by a model."""
from __future__ import annotations

from typing import Any, Dict, List

# Framework mapping (an opinion layer, labelled as such in the UI), not data.
THEME_TAILWINDS = {
    "Defence indigenisation": "Government push for domestic defence procurement and exports",
    "Digital Infrastructure": "Rising data consumption, cloud and digital public infrastructure",
    "AI services": "Enterprise AI adoption creates new services demand, and also pricing pressure",
    "AI": "Enterprise AI adoption",
    "AI infrastructure": "Domestic AI compute build-out",
    "Financialisation": "Shift of household savings into formal credit, deposits and markets",
    "Renewables": "India's non-fossil capacity targets and grid investment",
    "Infrastructure capex": "Sustained public capex on roads, rail, power and urban infrastructure",
    "Consumption": "Rising per-capita income and premiumisation",
    "Electronics manufacturing (PLI)": "Production-linked incentives for electronics made in India",
    "Semiconductors": "India Semiconductor Mission incentives",
    "Semiconductors (OSAT)": "India Semiconductor Mission incentives for assembly and test",
    "SpaceTech": "Opening of the space sector to private and export programmes",
    "EV transition": "Electric-vehicle adoption and supply-chain localisation",
    "Electrification": "Grid, transmission and industrial electrification spend",
    "Healthcare": "Growing healthcare spend and generics exports",
}


def _sub(score: Dict[str, Any], key: str):
    for p in score["pillars"]:
        for s in p["subs"]:
            if s["key"] == key:
                return s
    return None


def catalysts_and_risks(score: Dict[str, Any], val: Dict[str, Any]) -> Dict[str, List[str]]:
    cats, risks = [], []

    def v(key):
        s = _sub(score, key)
        return (s["value"], s) if s and s["status"] == "ok" else (None, s)

    g, _ = v("rev_cagr")
    if g is not None:
        (cats if g >= 14 else risks).append(f"Revenue grew {g:.1f}% a year over 3 years" +
                                            (" (fast)" if g >= 14 else ", below the 14% band the rubric rewards"))
    pg, _ = v("pat_cagr")
    if pg is not None:
        (cats if pg >= 15 else risks).append(f"Profit grew {pg:.1f}% a year over 3 years" if pg >= 15 else
                                             (f"Profit grew only {pg:.1f}% a year over 3 years, below the 15% band the rubric rewards"
                                              if pg >= 0 else f"Profit fell {abs(pg):.1f}% a year over 3 years"))
    m, _ = v("margin_exp")
    if m is not None:
        if m >= 150:
            cats.append(f"Margin is {m:.0f} bps above its 3-year average")
        elif m < -50:
            risks.append(f"Margin is {abs(m):.0f} bps below its 3-year average")
    de, _ = v("de")
    if de is not None and de > 0.6:
        risks.append(f"Debt is {de:.2f}x equity")
    cp, _ = v("cfo_pat")
    if cp is not None and cp < 0.8:
        risks.append(f"Only {cp:.2f}x of reported profit turned into operating cash over 3 years")
    elif cp is not None and cp >= 1.0:
        cats.append(f"Profits are backed by cash: CFO/PAT {cp:.2f}x over 3 years")
    rel, rel_s = v("pe_rel")
    if rel is not None:
        base = "its own 5-year median PE" if "own_pe_median_5y" in (rel_s or {}).get("inputs", {}) else "its peer-median PE"
        if rel <= 0.85:
            cats.append(f"Trades at {rel:.2f}x {base}")
        elif rel > 1.3:
            risks.append(f"Trades at {rel:.2f}x {base}")
    peg, _ = v("peg")
    if peg is not None and (peg > 2 or peg <= 0):
        risks.append("PEG above 2 (or EPS falling): price already assumes more growth than delivered")
    rs, _ = v("rs6m")
    if rs is not None:
        (cats if rs >= 0 else risks).append(f"6-month return is {rs:+.1f} points vs Nifty 50")
    rsi, _ = v("rsi")
    if rsi is not None and rsi > 75:
        risks.append(f"RSI {rsi:.0f}: short-term overbought")
    if val.get("status") == "ok" and val.get("reliability") == "low":
        risks.append("Free cash flow is low against profit, so the cash-flow valuation is only a floor")
    elif val.get("status") == "ok":
        b = val["scenarios"]["base"]
        if b.get("upside_pct") is not None:
            (cats if b["upside_pct"] > 0 else risks).append(
                f"Base-case model value {b['fair_value_per_share']:.0f} vs price, {b['upside_pct']:+.0f}%")
    return {"catalysts": cats[:5], "risks": risks[:5]}


def headline(name: str, score: Dict[str, Any]) -> str:
    ps = sorted([p for p in score["pillars"] if p["score"] is not None],
                key=lambda p: p["score"] / p["max"], reverse=True)
    best, worst = ps[0], ps[-1]
    return (f"{name}: {score['total']:.0f}/100, {score['verdict']}. "
            f"Strongest: {best['label']} ({best['score']:.1f}/{best['max']}). "
            f"Weakest: {worst['label']} ({worst['score']:.1f}/{worst['max']}).")


def tailwinds(themes: List[str]) -> List[Dict[str, str]]:
    return [{"theme": t, "tailwind": THEME_TAILWINDS.get(t, "")} for t in themes]
