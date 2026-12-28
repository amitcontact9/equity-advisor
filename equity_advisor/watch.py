"""Daily-watch helpers and the source comparison tool."""
from __future__ import annotations

import json
from typing import Any, Dict, List


def _index(snap: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {c["symbol"]: c for c in snap.get("companies", [])}


def diff_snapshots(old: Dict[str, Any], new: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Only the stocks whose verdict or Buy/Wait/Don't-buy signal changed."""
    o, n = _index(old), _index(new)
    out = []
    for sym, b in n.items():
        a = o.get(sym)
        if not a:
            continue
        va, vb = a["score"]["verdict"], b["score"]["verdict"]
        sa, sb = (a.get("signal") or {}).get("action"), (b.get("signal") or {}).get("action")
        if va != vb or sa != sb:
            out.append({"symbol": sym, "name": b["name"], "verdict_from": va, "verdict_to": vb,
                        "score_from": a["score"]["total"], "score_to": b["score"]["total"],
                        "signal_from": sa, "signal_to": sb,
                        "signal_reason": (b.get("signal") or {}).get("reason", "")})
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
