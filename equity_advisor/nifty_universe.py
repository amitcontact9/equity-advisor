"""The official Nifty 200 list, fetched on your PC and merged into the app's stock list.

Source: NSE Indices' own constituent files (the "Index Constituent" download on
niftyindices.com). Columns: Company Name, Industry, Symbol, Series, ISIN Code.
Tier: in the Nifty 100 list = Blue-chip, otherwise Mid-cap. Stocks in
config/universe.json keep their hand-set sector, tier, themes, peers and rules
(Rising Stars, conglomerates, utilities); new ones get peers from the same
industry in the list. The merged list is saved in cache/universe_nifty200.json
with the download time, and refreshed once a week.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(HERE, "cache")
MERGED = os.path.join(CACHE_DIR, "universe_nifty200.json")
REFRESH_S = 7 * 24 * 3600
SOURCES = {
    "nifty200": ["https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
                 "https://nsearchives.nseindia.com/content/indices/ind_nifty200list.csv"],
    "nifty100": ["https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv",
                 "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv"],
}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept": "text/csv,*/*"}

SECTOR_MAP = {
    "Information Technology": "IT Services",
    "Oil Gas & Consumable Fuels": "Oil, Gas & Fuels",
    "Automobile and Auto Components": "Auto",
    "Fast Moving Consumer Goods": "FMCG",
    "Healthcare": "Pharma & Healthcare",
    "Construction Materials": "Cement & Materials",
    "Telecommunication": "Telecom & Communications",
    "Realty": "Real Estate",
    "Metals & Mining": "Metals & Mining",
    "Media Entertainment & Publication": "Media",
}
LENDER = re.compile(r"\bbank\b|financ|fin ?serv|fincorp|credit|housing|leasing|capital\b|\bREC\b|shriram|muthoot|"
                    r"cholamandalam|manappuram|sbi cards|hudco|irfc|investment", re.I)
NOT_LENDER = re.compile(r"insurance|life|asset management|\bAMC\b|exchange|depositor|computer age|kfin|"
                        r"commodity|securities|broking|angel one|360 one|nuvama|motilal", re.I)


def parse_constituents(text: str) -> List[Dict[str, str]]:
    rows = []
    for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if r.get("Symbol") and (r.get("Series") in ("EQ", "BE", "", None)):
            rows.append(r)
    return rows


def _download(urls: List[str], timeout: int = 20) -> Optional[str]:
    import urllib.request
    for u in urls:
        try:
            req = urllib.request.Request(u, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode("utf-8", "replace")
            if "Symbol" in text[:400]:
                return text
        except Exception:
            continue
    return None


def sector_for(industry: str, name: str) -> str:
    if industry == "Financial Services":
        if re.search(r"\bbank\b", name, re.I):
            return "Banks"
        if NOT_LENDER.search(name):
            return "Insurance & Capital Markets"
        return "NBFC" if LENDER.search(name) else "Financial Services"
    return SECTOR_MAP.get(industry, industry or "Other")


def is_lender(industry: str, name: str) -> bool:
    return industry == "Financial Services" and bool(LENDER.search(name)) and not NOT_LENDER.search(name)


def merge(base: Dict[str, Any], n200: List[Dict[str, str]], n100: List[Dict[str, str]],
          fetched_at: str, source: str) -> Dict[str, Any]:
    big = {r["Symbol"] for r in n100}
    have = {s["symbol"]: s for s in base["stocks"]}
    by_ind: Dict[str, List[str]] = {}
    for r in n200:
        by_ind.setdefault(r.get("Industry", ""), []).append(r["Symbol"])
    stocks = []
    for s in base["stocks"]:                      # hand-set stocks first, unchanged
        s = dict(s)
        if s["symbol"] in {r["Symbol"] for r in n200}:
            s["in_nifty200"] = True
        stocks.append(s)
    for r in n200:
        sym = r["Symbol"]
        if sym in have:
            continue
        ind, name = r.get("Industry", ""), r.get("Company Name", sym)
        same = [x for x in by_ind.get(ind, []) if x != sym]
        tier = "Blue-chip" if sym in big else "Mid-cap"
        same.sort(key=lambda x: (("Blue-chip" if x in big else "Mid-cap") != tier, x))  # same tier first
        e = {"symbol": sym, "name": name, "sector": sector_for(ind, name), "tier": tier, "themes": [],
             "peers": same[:5], "nse_industry": ind, "in_nifty200": True, "auto": True}
        if is_lender(ind, name):
            e["bfsi"] = True
            e["peers"] = [x for x in same if is_lender(ind, next((q["Company Name"] for q in n200 if q["Symbol"] == x), x))][:5]
        if ind == "Power":
            e["utility"] = True
        stocks.append(e)
    out = dict(base)
    out["stocks"] = stocks
    out["index_list"] = {"name": "Nifty 200", "source": source, "fetched_at": fetched_at,
                         "count": len(n200), "blue_chip_from": "Nifty 100 list",
                         "note": "Official NSE Indices constituent file, downloaded on this PC"}
    return out


def load_merged(base: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        with open(MERGED, encoding="utf-8") as fh:
            m = json.load(fh)
        # hand-set entries may have changed in an update: re-apply them
        hand = {s["symbol"]: s for s in base["stocks"]}
        m["stocks"] = [dict(hand[s["symbol"]], in_nifty200=s.get("in_nifty200", False)) if s["symbol"] in hand else s
                       for s in m["stocks"]]
        for sym, s in hand.items():
            if sym not in {x["symbol"] for x in m["stocks"]}:
                m["stocks"].insert(0, s)
        for k in ("_note", "benchmark"):
            if k in base:
                m[k] = base[k]
        return m
    except Exception:
        return None


def refresh(base: Dict[str, Any], force: bool = False, log=print) -> Optional[Dict[str, Any]]:
    """Download the Nifty 200 and Nifty 100 lists (weekly) and save the merged stock list."""
    if not force and os.path.exists(MERGED) and time.time() - os.path.getmtime(MERGED) < REFRESH_S:
        return load_merged(base)
    t200, t100 = _download(SOURCES["nifty200"]), _download(SOURCES["nifty100"])
    if not t200:
        log("Nifty 200 list could not be downloaded; using the saved list" if os.path.exists(MERGED)
            else "Nifty 200 list could not be downloaded; scoring the app's own list only")
        return load_merged(base)
    n200, n100 = parse_constituents(t200), parse_constituents(t100 or "")
    if len(n200) < 150:
        log(f"Nifty 200 file had only {len(n200)} rows; ignored")
        return load_merged(base)
    os.makedirs(CACHE_DIR, exist_ok=True)
    for nm, t in (("ind_nifty200list.csv", t200), ("ind_nifty100list.csv", t100)):
        if t:
            with open(os.path.join(CACHE_DIR, nm), "w", encoding="utf-8") as fh:
                fh.write(t)
    m = merge(base, n200, n100, datetime.now(timezone.utc).isoformat(timespec="seconds"), SOURCES["nifty200"][0])
    tmp = MERGED + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(m, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, MERGED)
    log(f"Nifty 200 list: {len(n200)} stocks ({len(n100)} in the Nifty 100); app list now {len(m['stocks'])}")
    return m
