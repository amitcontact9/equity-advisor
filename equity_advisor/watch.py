"""Daily-watch helpers and the source comparison tool."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional


def _index(snap: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {c["symbol"]: c for c in snap.get("companies", [])}


def diff_snapshots(old: Dict[str, Any], new: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Only the stocks whose verdict changed."""
    o, n = _index(old), _index(new)
    out = []
    for sym, b in n.items():
        a = o.get(sym)
        if not a:
            continue
        va, vb = a["score"]["verdict"], b["score"]["verdict"]
        if va != vb:
            out.append({"symbol": sym, "name": b["name"], "verdict_from": va, "verdict_to": vb,
                        "score_from": a["score"]["total"], "score_to": b["score"]["total"]})
    return out


def diff_files(old_path: str, new_path: str) -> List[Dict[str, Any]]:
    with open(old_path, encoding="utf-8") as fh:
        old = json.load(fh)
    with open(new_path, encoding="utf-8") as fh:
        new = json.load(fh)
    return diff_snapshots(old, new)


def compare_sources(symbol: str) -> str:
    """Side-by-side sub-scores: Screener capture vs Yahoo, for one symbol (run on your PC)."""
    from .agents.agents import OrchestratorCIO
    from .data.factory import make_adapter
    from .snapshot import load_universe
    entry = next((s for s in load_universe()["stocks"] if s["symbol"] == symbol),
                 {"symbol": symbol, "name": symbol, "sector": "", "tier": "", "themes": [], "peers": []})
    rows, briefs = [], {}
    for src in ("capture", "yahoo"):
        try:
            ad = make_adapter(src)
            briefs[src] = OrchestratorCIO().analyse(ad.get_company(entry), ad.get_benchmark())
        except Exception as e:
            briefs[src] = None
            rows.append(f"{src}: unavailable ({type(e).__name__}: {e})")
    if not all(briefs.values()):
        return "\n".join(rows)

    def subs(b):
        return {s["key"]: s for p in b["score"]["pillars"] for s in p["subs"]}
    a, y = subs(briefs["capture"]), subs(briefs["yahoo"])
    fmt = lambda s: "Data Unavailable" if s["status"] != "ok" else f"{s['value']:.2f} -> {s['points']:g}"
    rows.append(f"{symbol}: Screener capture {briefs['capture']['score']['total']}  |  Yahoo {briefs['yahoo']['score']['total']}")
    rows.append(f"{'sub-metric':<16}{'Screener capture':>24}{'Yahoo':>24}")
    for k in a:
        mark = "" if fmt(a[k]) == fmt(y[k]) else "   <- differs"
        rows.append(f"{k:<16}{fmt(a[k]):>24}{fmt(y[k]):>24}{mark}")
    rows.append("Inputs behind any row: see the Deep-Dive Audit in the app for each source.")
    return "\n".join(rows)


# ------------------------------------------------------------------ evening watch
def _zone(b: Dict[str, Any]) -> Optional[str]:
    z = b.get("entry_zone") or {}
    return z.get("where") if z.get("status") == "ok" else None


def evening_changes(old: Dict[str, Any], new: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Verdict changes, and stocks that moved into (or below) their buying zone since the last run."""
    o, n = _index(old), _index(new)
    out = []
    for sym, b in n.items():
        a = o.get(sym)
        if not a:
            continue
        va, vb = a["score"]["verdict"], b["score"]["verdict"]
        za, zb = _zone(a), _zone(b)
        entered = zb in ("inside", "below") and za not in ("inside", "below")
        if va == vb and not entered:
            continue
        z = b.get("entry_zone") or {}
        out.append({"symbol": sym, "name": b["name"], "verdict_from": va, "verdict_to": vb,
                    "score_from": a["score"]["total"], "score_to": b["score"]["total"],
                    "price": b["price"]["price"], "zone_from": za, "zone_to": zb,
                    "zone_low": z.get("low"), "zone_high": z.get("high"), "entered_zone": entered})
    return out


def plain_lines(changes: List[Dict[str, Any]]) -> List[str]:
    rs = lambda v: f"₹{v:,.0f}" if v is not None else "n/a"
    lines = []
    for c in changes:
        bits = []
        if c["verdict_from"] != c["verdict_to"]:
            bits.append(f"{c['verdict_from']} to {c['verdict_to']} ({c['score_from']:.0f} to {c['score_to']:.0f}/100)")
        if c["entered_zone"]:
            where = "into" if c["zone_to"] == "inside" else "below"
            bits.append(f"price {rs(c['price'])} moved {where} its buying zone {rs(c['zone_low'])} to {rs(c['zone_high'])}")
        lines.append(f"{c['name']}: " + "; ".join(bits) + ".")
    return lines
