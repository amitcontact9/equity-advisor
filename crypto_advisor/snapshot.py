"""Build output/crypto_snapshot.json: scored, verified, timestamped briefs for the crypto tab."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from . import DISCLAIMER, RUBRIC_VERSION
from .adapters import ROOT, CaptureAdapter, LiveAdapter, load_universe
from .scoring import score_coin
from .story import story
from .verifier import verify

OUT = os.path.join(ROOT, "output", "crypto_snapshot.json")


def _brief(c, btc, as_of, usd_inr):
    sc = score_coin(c, btc, as_of)
    cl = c.weekly_close
    return {
        "symbol": c.symbol, "name": c.name, "role": c.role, "role_label": c.role_label,
        "price_usd": c.price_usd, "price_inr": c.price_usd * usd_inr if c.price_usd and usd_inr else None,
        "market_cap_usd": c.market_cap_usd, "volume_24h_usd": c.volume_24h_usd, "rank": c.rank,
        "pct_24h": c.pct_24h, "pct_7d": c.pct_7d, "pct_30d": c.pct_30d, "pct_1y": c.pct_1y,
        "ath_usd": c.ath_usd, "ath_date": c.ath_date,
        "weekly": {"open_ms": c.weekly_open_ms, "close": cl},
        "score": sc, "story": story(c, sc), "checks": verify(c, sc),
        "provenance": {k: v.__dict__ for k, v in c.provenance.items()},
    }


def build(mode: str = "live", as_of: Optional[datetime] = None, out: str = OUT) -> Dict[str, Any]:
    uni = load_universe()
    ad = LiveAdapter() if mode == "live" else CaptureAdapter()
    coins, skipped = [], []
    for e in uni["coins"]:
        try:
            coins.append(ad.get_coin(e))
        except Exception as ex:
            skipped.append({"symbol": e["symbol"], "reason": str(ex)})
    ad.cross_check(coins, uni)
    ctx = ad.get_context()
    btc = next((c for c in coins if c.symbol == "BTC"), None)
    if as_of is None:
        as_of = datetime.now(timezone.utc) if mode == "live" else datetime(2026, 12, 28, 9, 52, tzinfo=timezone.utc)
    briefs = [_brief(c, btc, as_of, ctx.usd_inr) for c in coins]
    briefs.sort(key=lambda b: b["score"]["total"], reverse=True)
    snap = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": ad.name,
        "context": {"usd_inr": ctx.usd_inr, "fear_greed": ctx.fear_greed, "fear_greed_label": ctx.fear_greed_label,
                    "provenance": {k: v.__dict__ for k, v in ctx.provenance.items()}},
        "coins": briefs, "skipped": skipped, "disclaimer": DISCLAIMER, "rubric_version": RUBRIC_VERSION,
    }
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=1)
    return snap
