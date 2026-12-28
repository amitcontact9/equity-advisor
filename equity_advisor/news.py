"""Recent headlines for one company from Google News' free RSS feed, fetched on your PC.

Each headline gets a simple tag from a fixed word list (positive / negative / neutral). The tag is a
word match, not a judgement of the news, and the headlines do not change the score. If the feed
cannot be reached, the app says "News not available in free feed" and shows nothing else.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(HERE, "cache", "news")
TTL = 6 * 3600
POS = re.compile(r"\b(wins?|bags?|order|orders|profit (rises|jumps|up)|beats?|upgrades?|record|approval|approved|expands?|"
                 r"expansion|acquires?|dividend|buyback|surges?|rall(y|ies)|soars?|gains?|launch(es)?|partnership)\b", re.I)
NEG = re.compile(r"\b(falls?|loss|losses|downgrades?|penalt(y|ies)|probe|fraud|resigns?|declines?|plunges?|cuts?|default|"
                 r"raids?|bans?|slumps?|tumbles?|misses|fine[sd]?|lawsuit|strike|recall|warning)\b", re.I)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}


def tag(title: str) -> str:
    p, n = bool(POS.search(title)), bool(NEG.search(title))
    return "positive" if p and not n else "negative" if n and not p else "neutral"


def parse_rss(xml_text: str, limit: int = 6) -> List[Dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = it.find("source")
        source = (src.text or "").strip() if src is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "").isoformat()
        except Exception:
            when = None
        link = (it.findtext("link") or "").strip()
        items.append({"title": title, "source": source, "published": when,
                      "link": link if link.startswith("https://") else None, "tag": tag(title)})
    items.sort(key=lambda x: x["published"] or "", reverse=True)
    return items[:limit]


def get_news(symbol: str, name: str, force: bool = False) -> Dict[str, Any]:
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, re.sub(r"[^A-Z0-9&-]", "_", symbol.upper()) + ".json")
    if not force and os.path.exists(path) and time.time() - os.path.getmtime(path) < TTL:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    q = urllib.parse.quote(f'"{name}" share')
    url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=12) as r:
            items = parse_rss(r.read().decode("utf-8", "replace"))
        out = {"status": "ok", "items": items, "source": "Google News RSS (free)",
               "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "note": "Tags are a simple word match on the headline, not a judgement. Headlines do not change the score."}
    except Exception as e:
        return {"status": "unavailable", "items": [], "note": "News not available in free feed",
                "detail": type(e).__name__}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    return out
