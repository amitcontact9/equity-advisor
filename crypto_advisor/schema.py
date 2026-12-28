from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Provenance:
    source: str          # e.g. "CoinPaprika /v1/tickers"
    url: str
    fetched_at: str      # ISO UTC
    note: str = ""


@dataclass
class CoinData:
    symbol: str
    name: str
    role: str
    role_label: str
    price_usd: Optional[float] = None
    market_cap_usd: Optional[float] = None
    volume_24h_usd: Optional[float] = None
    rank: Optional[int] = None
    total_supply: Optional[float] = None
    max_supply: Optional[float] = None        # None when the asset has no cap (source sends 0)
    first_data_at: Optional[str] = None
    ath_usd: Optional[float] = None
    ath_date: Optional[str] = None
    pct_from_ath: Optional[float] = None
    pct_24h: Optional[float] = None
    pct_7d: Optional[float] = None
    pct_30d: Optional[float] = None
    pct_1y: Optional[float] = None
    weekly_open_ms: List[int] = field(default_factory=list)
    weekly_close: List[float] = field(default_factory=list)   # oldest first, last = week still open
    chain_tvl_usd: Optional[float] = None
    cross_check_price_usd: Optional[float] = None             # CoinGecko, when it answered
    provenance: Dict[str, Provenance] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        d = dict(self.__dict__)
        d["provenance"] = {k: v.__dict__ for k, v in self.provenance.items()}
        return d


@dataclass
class MarketContext:
    usd_inr: Optional[float] = None
    fear_greed: Optional[int] = None
    fear_greed_label: Optional[str] = None
    provenance: Dict[str, Provenance] = field(default_factory=dict)
