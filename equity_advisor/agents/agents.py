"""Orchestrator-subagent + verifier system.

The 'agents' are deterministic Python components, not language models: each
one owns one lens on the same verified CompanyData and returns a section of the
advisory brief. The orchestrator (CIO) runs them in parallel and the verifier
checks the result before anything is shown.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..schema import CompanyData, BenchmarkData
from ..engine import scoring, valuation, narrative, story, forensic, projection
from ..engine.indicators import safe_div, close_on_or_before, months_back
from ..verifier import verify


def size_band(mcap_cr):
    """Approximate SEBI/AMFI size bands by market cap (app's approximation, not the official list)."""
    if mcap_cr is None:
        return "Unknown"
    return "Large-cap" if mcap_cr >= 100000 else "Mid-cap" if mcap_cr >= 30000 else "Small-cap"


class PriceMarketAgent:
    name = "Price & Market Context"

    def run(self, c: CompanyData, bench: Optional[BenchmarkData]) -> Dict[str, Any]:
        m = scoring.momentum_inputs(c, bench)
        q = c.quote
        ret = {}
        if c.price_dates:
            for label, days in (("1M", 30), ("3M", 91), ("6M", 182)):
                p = close_on_or_before(c.price_dates, c.price_close, months_back(c.price_dates[-1], days))
                if p:
                    ret[label] = round((c.price_close[-1] / p[1] - 1) * 100, 2)
        return {
            "price": q.price, "price_as_of": q.as_of, "last_close": m["price"], "last_close_date": m["last_date"],
            "high_52w": q.high_52w, "low_52w": q.low_52w,
            "from_52w_high_pct": round((q.price / q.high_52w - 1) * 100, 1) if q.price and q.high_52w else None,
            "dma50": round(m["dma50"], 2) if m["dma50"] else None,
            "dma200": round(m["dma200"], 2) if m["dma200"] else None,
            "rsi14": round(m["rsi14"], 1) if m["rsi14"] is not None else None,
            "returns_pct": ret,
            "returns_note": "1Y/3Y/5Y returns need a longer price history than the free capture holds; the Yahoo adapter on your PC fills them.",
            "chart": {"dates": c.price_dates, "close": c.price_close},
        }


class FinancialForensicAgent:
    name = "3-5 Year Financial & Forensic (Buffett + PwC lens)"

    def run(self, c: CompanyData) -> Dict[str, Any]:
        a = c.annual
        opm = [round(safe_div(o, s) * 100, 2) if safe_div(o, s) is not None else None
               for o, s in zip(a.operating_profit, a.sales)]
        npm = [round(safe_div(n, s) * 100, 2) if safe_div(n, s) is not None else None
               for n, s in zip(a.net_profit, a.sales)]
        de = [round(safe_div(b, e), 3) if safe_div(b, e) is not None else None
              for b, e in zip(a.borrowings, a.equity)]
        flags = []
        if a.cfo and a.net_profit and all(x is not None for x in a.cfo[-3:] + a.net_profit[-3:]):
            if sum(a.cfo[-3:]) < 0.8 * sum(a.net_profit[-3:]):
                flags.append("Operating cash flow trails reported profit (3-year sum below 80%)")
        ta = a.total_assets
        for i in range(1, len(ta)):
            if ta[i] and ta[i - 1] and ta[i] / ta[i - 1] - 1 > 0.40:
                flags.append(f"Total assets grew {(ta[i] / ta[i - 1] - 1) * 100:.0f}% in {a.years[i]} (fast growth or an acquisition)"
                             "; multi-year growth rates may not be like-for-like")
        if c.is_bfsi:
            flags.append("Bank/NBFC: cash-flow and debt ratios are not meaningful; BFSI override applied")
        return {
            "years": a.years, "sales_cr": a.sales, "operating_profit_cr": a.operating_profit,
            "net_profit_cr": a.net_profit, "eps": a.eps, "opm_pct": opm, "npm_pct": npm,
            "borrowings_cr": a.borrowings, "equity_cr": a.equity, "debt_to_equity": de,
            "cfo_cr": a.cfo, "fcf_cr": a.fcf, "ttm_sales_cr": c.ttm_sales, "ttm_net_profit_cr": c.ttm_net_profit,
            "flags": flags,
            "not_in_free_feed": ["Marketing spend", "R&D breakup" if c.rnd_pct_sales is None else None,
                                 "Promoter pledge", "Capital adequacy" if c.is_bfsi else None],
        }


class PeerStrategyAgent:
    name = "Peer Group & Strategy (MBB lens)"

    def run(self, c: CompanyData) -> Dict[str, Any]:
        rows = []
        a, q = c.annual, c.quote
        own_roe = None
        if len(a.net_profit) >= 2 and None not in (a.net_profit[-1], a.equity[-1], a.equity[-2]) and (a.equity[-1] + a.equity[-2]) > 0:
            own_roe = a.net_profit[-1] / ((a.equity[-1] + a.equity[-2]) / 2) * 100
        for p in c.peers:
            nm = safe_div(p.np_qtr_cr, p.sales_qtr_cr)
            roe, pb = p.roe_pct, p.pb
            if p.is_self:
                roe = roe if roe is not None else own_roe
                pb = pb if pb is not None else safe_div(q.price, q.book_value)
            rows.append({"name": p.name, "is_self": p.is_self, "pe": p.pe, "market_cap_cr": p.market_cap_cr,
                         "sales_qtr_cr": p.sales_qtr_cr, "np_qtr_cr": p.np_qtr_cr,
                         "net_margin_qtr_pct": round(nm * 100, 2) if nm is not None else None,
                         "roce_pct": p.roce_pct,
                         "roe_pct": round(roe, 1) if roe is not None else None,
                         "pb": round(pb, 2) if pb is not None else None})
        pm, note = scoring.peer_median_pe(c)
        return {"rows": rows, "peer_median_pe": pm, "peer_median_note": note,
                "margin_basis": "latest quarter (net profit / revenue of the latest reported quarter)",
                "source_note": "Peer set and latest-quarter figures as listed by the data source."
                               + (" For banks the table shows ROE and P/B instead of ROCE, which is not meaningful for lenders."
                                  " ROE for the stock itself is its latest fiscal year on average equity." if c.is_bfsi else "")}


class PredictiveValuationMacroAgent:
    name = "Predictive Valuation & Macro"

    def run(self, c: CompanyData) -> Dict[str, Any]:
        v = valuation.valuation_outlook(c)
        a = c.annual
        if v.get("status") == "ok" and not c.is_bfsi:
            f3 = [x for x in a.fcf[-3:] if x is not None]
            p3 = [x for x in a.net_profit[-3:] if x is not None]
            conv = sum(f3) / sum(p3) if f3 and p3 and sum(p3) > 0 else None
            v["fcf_to_profit_3y"] = round(conv, 2) if conv is not None else None
            if conv is not None and conv < 0.5:
                v["reliability"] = "low"
                v["reliability_note"] = (f"Free cash flow was only {conv:.2f}x of net profit over 3 years (working capital "
                                         "or heavy capex), so a cash-flow DCF understates value. Treat the range as a floor.")
            else:
                v["reliability"] = "normal"
        v["tailwinds"] = narrative.tailwinds(c.themes)
        v["tailwinds_note"] = "Theme tailwinds are this app's framework mapping, not data."
        return v


GUARDRAIL_RULE = ("Sanity guardrail: when the base-case fair value is more than 15% below today's price, the stance is "
                  "capped at Hold, however high the score. It is skipped when the valuation is marked low-reliability "
                  "(a cash-flow model that only gives a floor).")
GUARDRAIL_TEXT = "Quality business, currently priced above model fair value."


def guardrail(score: Dict[str, Any], val: Dict[str, Any]) -> None:
    """Cap Strong Accumulate / Accumulate at Hold when the base fair value is >15% below the price."""
    score["verdict_from_score"] = score["verdict"]
    base = (val.get("scenarios") or {}).get("base") or {}
    up = base.get("upside_pct")
    applies = (val.get("status") == "ok" and val.get("reliability") != "low" and up is not None and up < -15)
    score["guardrail"] = {"rule": GUARDRAIL_RULE, "applied": False, "base_upside_pct": up}
    if applies and score["verdict"] in ("Strong Accumulate", "Accumulate"):
        score["verdict"] = "Hold"
        score["guardrail"].update(applied=True, text=GUARDRAIL_TEXT,
                                  detail=f"Score {score['total']:.0f}/100 says {score['verdict_from_score']}, but the "
                                         f"base-case value is {up:+.0f}% vs price, so the stance is capped at Hold.")


class OrchestratorCIO:
    """Routes work to subagents in parallel, then scores, verifies and synthesises."""

    def __init__(self):
        self.price = PriceMarketAgent()
        self.fin = FinancialForensicAgent()
        self.peer = PeerStrategyAgent()
        self.val = PredictiveValuationMacroAgent()

    def analyse(self, c: CompanyData, bench: Optional[BenchmarkData]) -> Dict[str, Any]:
        with ThreadPoolExecutor(max_workers=5) as ex:
            f_price = ex.submit(self.price.run, c, bench)
            f_fin = ex.submit(self.fin.run, c)
            f_peer = ex.submit(self.peer.run, c)
            f_val = ex.submit(self.val.run, c)
            f_score = ex.submit(scoring.score_company, c, bench)
            price, fin, peer, val, score = (f.result() for f in (f_price, f_fin, f_peer, f_val, f_score))
        guardrail(score, val)
        outlook = narrative.catalysts_and_risks(score, val)
        fz = forensic.check(c, score)
        upd = c.provenance.get("quote")
        brief_story = {
            "forensic": fz,
            "updated_at": upd.fetched_at if upd else None,
            "updated_source": upd.provider if upd else None,
            "why_consider": story.why_consider(c, score, outlook),
            "ratio_cards": story.ratio_cards(c, score),
            "lens": story.conglomerate_lens(c, score),
            "scenario_lines": projection.scenario_lines(c, val),
            "projection": projection.projection(c, val),
            "entry_zone": projection.entry_zone(c, val),
            "stop_loss": projection.stop_loss(c),
            "analyst": c.analyst or {"status": "Not available in free feed"},
            "events": c.events or {},
        }
        brief = {
            "symbol": c.symbol, "yahoo_ticker": c.yahoo_ticker, "name": c.name, "sector": c.sector,
            "tier": c.tier, "themes": c.themes, "is_bfsi": c.is_bfsi,
            "size_band": size_band(c.quote.market_cap_cr),
            "headline": narrative.headline(c.name, score),
            "about": c.about, "score": score, "price": price, "financials": fin,
            "peers": peer, "valuation": val, "outlook": outlook,
            "conglomerate": c.conglomerate, **brief_story,
            "provenance": {k: vars(v) for k, v in c.provenance.items()},
            "data_warnings": c.warnings,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        brief["verification"] = verify(c, brief, bench)
        return brief
