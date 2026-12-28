import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from crypto_advisor.adapters import CaptureAdapter, load_universe  # noqa: E402
from crypto_advisor.indicators import ann_vol_weekly, max_drawdown, ret, sma  # noqa: E402
from crypto_advisor.schema import CoinData  # noqa: E402
from crypto_advisor.scoring import NOT_APPLICABLE, UNAVAILABLE, ladder, score_coin, verdict_for  # noqa: E402
from crypto_advisor.snapshot import build  # noqa: E402

AS_OF = datetime(2026, 12, 28, 9, 52, tzinfo=timezone.utc)


def test_indicators_basic():
    assert abs(ret([100, 110, 121], 2) - 0.21) < 1e-12
    assert max_drawdown([100, 120, 60, 90]) == -0.5
    assert sma([1, 2, 3, 4], 2) == 3.5
    assert ann_vol_weekly([100] * 20) == 0


def test_ladder_edges():
    steps = [(100, 10), (20, 8)]
    assert ladder(100, steps) == 10 and ladder(99.999, steps) == 8 and ladder(1, steps) == 0
    assert verdict_for(80) == "Strong Accumulate" and verdict_for(64.9) == "Hold" and verdict_for(34.9) == "Avoid"


def _coins():
    ad = CaptureAdapter()
    return {e["symbol"]: ad.get_coin(e) for e in load_universe()["coins"]}


def test_capture_has_53_weekly_closes_for_every_coin():
    for sym, c in _coins().items():
        assert len(c.weekly_close) == 53, sym
        assert len(set(b - a for a, b in zip(c.weekly_open_ms[:-1], c.weekly_open_ms[1:]))) == 1


def test_btc_real_numbers():
    c = _coins()["BTC"]
    assert c.weekly_close[0] == 91529.73 and c.weekly_close[-1] == 48313.54
    assert abs(ret(c.weekly_close, 52) - (48313.54 / 91529.73 - 1)) < 1e-12
    assert c.max_supply == 21000000


def test_pillar_maxima_and_total():
    cs = _coins()
    for sym, c in cs.items():
        s = score_coin(c, cs["BTC"], AS_OF)
        assert sum(p["max"] for p in s["pillars"]) == 100
        assert 0 <= s["total"] <= 100
        for p in s["pillars"]:
            for x in p["subs"]:
                if x["status"] == "ok":
                    assert 0 <= x["points"] <= x["max"]


def test_roles_not_applicable_and_normalised():
    cs = _coins()
    btc = score_coin(cs["BTC"], cs["BTC"], AS_OF)
    adop = next(p for p in btc["pillars"] if p["key"] == "adoption")
    tvl = next(x for x in adop["subs"] if x["key"] == "tvl")
    assert tvl["status"] == NOT_APPLICABLE and adop["normalised"]
    rel = next(x for p in btc["pillars"] for x in p["subs"] if x["key"] == "rel_btc")
    assert rel["status"] == NOT_APPLICABLE
    eth = score_coin(cs["ETH"], cs["BTC"], AS_OF)
    assert next(x for p in eth["pillars"] for x in p["subs"] if x["key"] == "tvl")["status"] == "ok"


def test_missing_history_is_unavailable_not_invented():
    c = CoinData(symbol="X", name="X", role="payments", role_label="p", price_usd=1, market_cap_usd=2e9,
                 volume_24h_usd=1e8, rank=30, total_supply=2e9, max_supply=None, first_data_at="2020-01-01T00:00:00Z")
    s = score_coin(c, None, AS_OF)
    vol = next(x for p in s["pillars"] for x in p["subs"] if x["key"] == "vol_ann")
    assert vol["status"] == UNAVAILABLE and vol["points"] is None


def test_trend_guard_caps_verdict():
    cs = _coins()
    s = score_coin(cs["BTC"], cs["BTC"], AS_OF)
    if s["verdict_from_score"] in ("Accumulate", "Strong Accumulate"):
        assert s["verdict"] == "Hold" and s["trend_guard"]


def test_snapshot_build_and_checks(tmp_path):
    out = tmp_path / "snap.json"
    snap = build("capture", AS_OF, str(out))
    assert len(snap["coins"]) == 8 and not snap["skipped"]
    assert 80 < snap["context"]["usd_inr"] < 110
    for b in snap["coins"]:
        fails = [c for c in b["checks"] if not c["passed"] and c["level"] == "fail"]
        assert not fails, (b["symbol"], fails)
        assert "Not investment advice" in snap["disclaimer"] and "unregulated" in snap["disclaimer"]
    json.loads(out.read_text())


def test_live_adapter_parses_real_response_shapes(monkeypatch):
    """Feed LiveAdapter the exact JSON shapes the public APIs return (rebuilt from the captures)."""
    from crypto_advisor import adapters as A
    cap = CaptureAdapter()
    uni = load_universe()
    pap = {e["paprika_id"]: json.load(open(os.path.join(ROOT, "raw_capture", "coinpaprika", e["paprika_id"] + ".json")))
           for e in uni["coins"]}
    llama = json.load(open(os.path.join(ROOT, "raw_capture", "defillama_chains_tvl.json")))["chains"]

    def fake_get(url, timeout=20):
        if "coinpaprika" in url and "usdt-tether" in url:
            return {"quotes": {"INR": {"price": 93.384}, "USD": {"price": 0.99915}}}
        if "coinpaprika" in url:
            return pap[url.rsplit("/", 1)[1]]
        if "binance" in url:
            sym = url.split("symbol=")[1].split("&")[0]
            o, c, _ = cap._read_candles(sym)
            return [[o[i], "0", "0", "0", str(c[i]), "0", o[i] + 604799999, "0", 0, "0", "0", "0"] for i in range(len(c))]
        if "llama" in url:
            return llama
        if "alternative.me" in url:
            return {"data": [{"value": "13", "value_classification": "Extreme Fear"}]}
        raise OSError("429 Too Many Requests")  # CoinGecko throttled

    monkeypatch.setattr(A, "_get", fake_get)
    ad = A.LiveAdapter(pause=0)
    coins = [ad.get_coin(e) for e in uni["coins"]]
    ad.cross_check(coins, uni)
    ctx = ad.get_context()
    btc = coins[0]
    assert btc.weekly_close[-1] == 48313.54 and btc.max_supply == 21000000 and btc.chain_tvl_usd > 0
    assert coins[1].max_supply is None  # Ethereum: source sends 0 = no cap
    assert all(c.cross_check_price_usd is None for c in coins)
    assert 93 < ctx.usd_inr < 94 and ctx.fear_greed == 13


def test_api_router(tmp_path, monkeypatch):
    import pytest
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from crypto_advisor import api, snapshot
    out = tmp_path / "s.json"
    monkeypatch.setattr(api, "OUT", str(out))
    snapshot.build("capture", AS_OF, str(out))
    app = fastapi.FastAPI()
    app.include_router(api.router)
    cl = TestClient(app)
    assert cl.get("/crypto").status_code == 200
    j = cl.get("/crypto_snapshot.json").json()
    assert len(j["coins"]) == 8
