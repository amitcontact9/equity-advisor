"""Data adapters. Agents and the UI only see CoinData / MarketContext.

LiveAdapter   - free public endpoints, no API key, no account, read-only:
                CoinPaprika tickers (price, market cap, volume, supply, ATH, % changes, INR rate),
                Binance public market data (weekly candles), DeFiLlama (chain TVL),
                alternative.me (Fear & Greed), CoinGecko keyless (optional price cross-check;
                it rate-limits hard, so a miss is normal and only skips the cross-check).
CaptureAdapter - reads verbatim captures in raw_capture/ (what the shipped snapshot was built from).

Nothing here can trade, sign, move funds or log in anywhere.
"""
from __future__ import annotations

import csv
import io
import json
import os
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .schema import CoinData, MarketContext, Provenance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE = os.path.join(ROOT, "raw_capture")
WEEK_MS = 7 * 24 * 3600 * 1000

PAPRIKA = "https://api.coinpaprika.com/v1/tickers/{id}"
BINANCE = "https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1w&limit=53"
LLAMA = "https://api.llama.fi/v2/chains"
FNG = "https://api.alternative.me/fng/?limit=1"
GECKO = "https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd"
USDT_INR = "https://api.coinpaprika.com/v1/tickers/usdt-tether?quotes=USD,INR"


def load_universe() -> Dict[str, Any]:
    with open(os.path.join(ROOT, "config", "coins.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "personal-advisor/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _cap(x) -> Optional[float]:
    return float(x) if x not in (None, 0, 0.0, "0") else None


def _from_paprika(entry: Dict[str, Any], t: Dict[str, Any], url: str, fetched: str) -> CoinData:
    q = t["quotes"]["USD"]
    c = CoinData(symbol=entry["symbol"], name=entry["name"], role=entry["role"], role_label=entry["role_label"])
    c.price_usd = q.get("price")
    c.market_cap_usd = q.get("market_cap")
    c.volume_24h_usd = q.get("volume_24h")
    c.rank = t.get("rank")
    c.total_supply = _cap(t.get("total_supply"))
    c.max_supply = _cap(t.get("max_supply"))
    c.first_data_at = t.get("first_data_at")
    c.ath_usd, c.ath_date, c.pct_from_ath = q.get("ath_price"), q.get("ath_date"), q.get("percent_from_price_ath")
    c.pct_24h, c.pct_7d, c.pct_30d, c.pct_1y = (q.get("percent_change_24h"), q.get("percent_change_7d"),
                                               q.get("percent_change_30d"), q.get("percent_change_1y"))
    c.provenance["market"] = Provenance("CoinPaprika /v1/tickers", url, fetched,
                                        f"source last_updated {t.get('last_updated')}")
    return c


class LiveAdapter:
    name = "live"

    def __init__(self, pause: float = 0.4):
        self.pause = pause
        self._llama: Optional[List[Dict[str, Any]]] = None

    def _tvl(self, chain: Optional[str]) -> (Optional[float], Optional[Provenance]):
        if not chain:
            return None, None
        if self._llama is None:
            try:
                self._llama = _get(LLAMA)
            except Exception:
                self._llama = []
        for row in self._llama:
            if row.get("gecko_id") == chain:
                return row.get("tvl"), Provenance("DeFiLlama /v2/chains", LLAMA, _now(), f"chain {row.get('name')}")
        return None, None

    def get_coin(self, entry: Dict[str, Any]) -> CoinData:
        url = PAPRIKA.format(id=entry["paprika_id"])
        c = _from_paprika(entry, _get(url), url, _now())
        time.sleep(self.pause)
        k_url = BINANCE.format(sym=entry["binance"])
        try:
            rows = _get(k_url)
            c.weekly_open_ms = [int(r[0]) for r in rows]
            c.weekly_close = [float(r[4]) for r in rows]
            c.provenance["candles"] = Provenance("Binance public market data /api/v3/klines 1w", k_url, _now(),
                                                 "last candle is the week still open")
        except Exception as e:  # weekly history then shows as Data Unavailable
            c.provenance["candles"] = Provenance("Binance public market data", k_url, _now(), f"failed: {e}")
        tvl, p = self._tvl(entry.get("llama_chain"))
        c.chain_tvl_usd = tvl
        if p:
            c.provenance["tvl"] = p
        return c

    def cross_check(self, coins: List[CoinData], universe: Dict[str, Any]) -> None:
        ids = ",".join(e["coingecko_id"] for e in universe["coins"])
        url = GECKO.format(ids=ids)
        try:
            data = _get(url)
        except Exception:
            return  # keyless CoinGecko throttles often; the verifier says the cross-check was skipped
        by_sym = {e["symbol"]: e["coingecko_id"] for e in universe["coins"]}
        for c in coins:
            v = (data.get(by_sym[c.symbol]) or {}).get("usd")
            if v:
                c.cross_check_price_usd = float(v)
                c.provenance["cross_check"] = Provenance("CoinGecko keyless /simple/price", url, _now())

    def get_context(self) -> MarketContext:
        m = MarketContext()
        try:
            t = _get(USDT_INR)
            m.usd_inr = t["quotes"]["INR"]["price"] / t["quotes"]["USD"]["price"]
            m.provenance["usd_inr"] = Provenance("CoinPaprika USDT quotes (INR / USD)", USDT_INR, _now(),
                                                 "implied rate from Tether priced in INR and USD")
        except Exception:
            pass
        try:
            f = _get(FNG)["data"][0]
            m.fear_greed, m.fear_greed_label = int(f["value"]), f["value_classification"]
            m.provenance["fear_greed"] = Provenance("alternative.me Crypto Fear & Greed Index", FNG, _now())
        except Exception:
            pass
        return m


class CaptureAdapter:
    """Reads the verbatim captures shipped in raw_capture/ (built 28 Dec 2026 from the cloud browser)."""
    name = "capture"

    def __init__(self, folder: str = CAPTURE):
        self.folder = folder
        with open(os.path.join(folder, "defillama_chains_tvl.json"), encoding="utf-8") as fh:
            self._llama = json.load(fh)
        p = os.path.join(folder, "coingecko_markets_top10.json")
        self._gecko = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None

    def _read_candles(self, sym: str):
        path = os.path.join(self.folder, f"{sym}_1w.csv")
        meta, body = {}, []
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("#"):
                    s = line[1:].strip()
                    if s.startswith("source:"):
                        meta["url"] = s.split(":", 1)[1].strip()
                    elif s.startswith("fetched:"):
                        meta["fetched"] = s.split(":", 1)[1].strip()
                    elif s.startswith("first_open_time_ms="):
                        meta["first"] = int(s.split("=", 1)[1])
                else:
                    body.append(line)
        rows = list(csv.DictReader(io.StringIO("".join(body))))
        closes = [float(r["close"]) for r in rows]
        if "open_time_ms" in rows[0]:
            opens = [int(r["open_time_ms"]) for r in rows]
        else:
            opens = [meta["first"] + i * WEEK_MS for i in range(len(rows))]
        return opens, closes, meta

    def get_coin(self, entry: Dict[str, Any]) -> CoinData:
        path = os.path.join(self.folder, "coinpaprika", f"{entry['paprika_id']}.json")
        with open(path, encoding="utf-8") as fh:
            t = json.load(fh)
        c = _from_paprika(entry, t, t["_source"], t["_fetched"])
        opens, closes, meta = self._read_candles(entry["binance"])
        c.weekly_open_ms, c.weekly_close = opens, closes
        c.provenance["candles"] = Provenance("Binance public market data /api/v3/klines 1w", meta.get("url", ""),
                                             meta.get("fetched", ""), "verbatim capture; last candle is the week still open")
        for row in self._llama["chains"]:
            if entry.get("llama_chain") and row["gecko_id"] == entry["llama_chain"]:
                c.chain_tvl_usd = row["tvl"]
                c.provenance["tvl"] = Provenance("DeFiLlama /v2/chains", self._llama["_source"], self._llama["_fetched"],
                                                 f"chain {row['name']}")
        if self._gecko:
            for g in self._gecko["coins"]:
                if g["id"] == entry["coingecko_id"]:
                    c.cross_check_price_usd = g["current_price"]
                    c.provenance["cross_check"] = Provenance("CoinGecko keyless /coins/markets",
                                                             self._gecko["_source"], self._gecko["_fetched"])
        return c

    def cross_check(self, coins, universe):
        return None  # already filled from the capture

    def get_context(self) -> MarketContext:
        m = MarketContext()
        t = json.load(open(os.path.join(self.folder, "coinpaprika", "usdt-tether_inr.json"), encoding="utf-8"))
        m.usd_inr = t["quotes"]["INR"]["price"] / t["quotes"]["USD"]["price"]
        m.provenance["usd_inr"] = Provenance("CoinPaprika USDT quotes (INR / USD)", t["_source"], t["_fetched"],
                                             "implied rate from Tether priced in INR and USD")
        f = json.load(open(os.path.join(self.folder, "fear_greed.json"), encoding="utf-8"))
        d = f["data"][0]
        m.fear_greed, m.fear_greed_label = int(d["value"]), d["value_classification"]
        m.provenance["fear_greed"] = Provenance("alternative.me Crypto Fear & Greed Index", f["_source"], f["_fetched"])
        return m
