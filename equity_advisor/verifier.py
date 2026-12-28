"""Zero-hallucination verifier & QA agent.

Cross-checks every brief against the raw CompanyData it was built from and
against internal identities. A 'fail' blocks the brief from being shown as
verified; a 'warn' is shown to the user next to the number it concerns.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from .schema import CompanyData, BenchmarkData
from .engine.scoring import verdict_for, UNAVAILABLE


def _walk_numbers(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_numbers(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_numbers(v, f"{path}[{i}]")
    elif isinstance(obj, float):
        yield path, obj


def verify(c: CompanyData, brief: Dict[str, Any], bench: Optional[BenchmarkData]) -> Dict[str, Any]:
    checks: List[Dict[str, str]] = []

    def add(name, ok, detail, level="fail"):
        checks.append({"check": name, "status": "pass" if ok else level, "detail": detail})

    # 1 provenance
    for k in ("quote", "annual", "prices"):
        p = c.provenance.get(k)
        add(f"provenance:{k}", bool(p and p.fetched_at and p.url),
            f"{p.provider if p else '?'} at {p.fetched_at if p else '?'}")
    # 2 fiscal years consecutive
    yrs = [int(y.split()[-1]) for y in c.annual.years]
    add("fiscal years consecutive", yrs == list(range(yrs[0], yrs[0] + len(yrs))) if yrs else False,
        ", ".join(c.annual.years))
    # 3 balance sheet sanity: equity + borrowings <= total assets
    bad = [y for y, e, b, t in zip(c.annual.years, c.annual.equity, c.annual.borrowings, c.annual.total_assets)
           if None not in (e, b, t) and e + b > t + 1]
    add("balance sheet: equity + borrowings <= total assets", not bad, "violations: " + (", ".join(bad) or "none"))
    # 4 own row in peer table matches the quote
    own = next((p for p in c.peers if p.is_self), None)
    if c.peers:
        add("peer table own row matches quote", own is not None and own.pe == c.quote.pe_ttm,
            f"own PE {own.pe if own else None} vs quote PE {c.quote.pe_ttm}", "warn")
    # 5 price series vs quoted price
    if c.price_close and c.quote.price:
        gap = abs(c.price_close[-1] / c.quote.price - 1) * 100
        add("last close within 2% of quoted price", gap <= 2.0,
            f"close {c.price_close[-1]} on {c.price_dates[-1]} vs quote {c.quote.price} ({gap:.2f}% apart)", "warn")
    # 6 PE consistency: market cap / TTM profit
    if c.quote.market_cap_cr and c.ttm_net_profit and c.quote.pe_ttm and c.ttm_net_profit > 0:
        implied = c.quote.market_cap_cr / c.ttm_net_profit
        gap = abs(implied / c.quote.pe_ttm - 1) * 100
        add("PE consistent with market cap / TTM profit (10%)", gap <= 10,
            f"implied {implied:.1f} vs stated {c.quote.pe_ttm} ({gap:.1f}% apart; source PE may use a different profit line)",
            "warn")
    # 7 score arithmetic
    sc = brief["score"]
    ok = True
    for p in sc["pillars"]:
        for s in p["subs"]:
            if s["status"] == "ok":
                if not (0 <= s["points"] <= s["max"]):
                    ok = False
                if s["value"] is None:
                    ok = False
            elif s["points"] is not None or s["status"] != UNAVAILABLE:
                ok = False
        av = [s for s in p["subs"] if s["status"] == "ok"]
        amax = sum(s["max"] for s in av)
        if amax:
            exp = sum(s["points"] for s in av) / amax * p["max"]
            ok = ok and abs(exp - p["score"]) < 0.01
    usable = [p for p in sc["pillars"] if p["score"] is not None]
    tot = sum(p["score"] for p in usable) / sum(p["max"] for p in usable) * 100
    expect = verdict_for(sc["total"])
    g = sc.get("guardrail") or {}
    if g.get("applied") and expect in ("Strong Accumulate", "Accumulate"):
        expect = "Hold"   # the fair-value guardrail caps the stance; re-checked here
    ok = ok and abs(tot - sc["total"]) < 0.06 and expect == sc["verdict"]
    add("score arithmetic and verdict re-computed", ok, f"total {sc['total']} -> {sc['verdict']}")
    # 8 every ok sub-metric's inputs are present
    missing = []
    for p in sc["pillars"]:
        for s in p["subs"]:
            if s["status"] == "ok":
                for k, v in s["inputs"].items():
                    # context-only inputs (shown for transparency, not used in the formula) may be empty
                    if v is None and k not in ("debt_free", "capital_adequacy_pct") and not k.endswith("_not_used"):
                        missing.append(f"{s['key']}.{k}")
    add("all scored sub-metrics have their raw inputs", not missing, ", ".join(missing) or "complete")
    # 9 no NaN / inf anywhere
    bad = [pth for pth, v in _walk_numbers(brief) if math.isnan(v) or math.isinf(v)]
    add("no NaN or infinite numbers", not bad, ", ".join(bad[:5]) or "clean")
    # 10 benchmark present for relative strength
    add("benchmark loaded", bench is not None and bool(bench.close), bench.name if bench else "none", "warn")
    status = "fail" if any(ch["status"] == "fail" for ch in checks) else (
        "warn" if any(ch["status"] == "warn" for ch in checks) else "pass")
    return {"status": status, "checks": checks}
