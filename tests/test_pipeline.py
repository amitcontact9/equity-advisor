"""End-to-end tests on the real captured NSE data (TCS, HDFCBANK, RELIANCE, BEL)
plus adapter tests with an injected fake yfinance (no network needed)."""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd
import pytest

from equity_advisor.data.screener_capture import ScreenerCaptureAdapter, parse_row, parse_peer_line
from equity_advisor.data.yahoo_adapter import YahooAdapter
from equity_advisor.data.cache import Cache
from equity_advisor.agents.agents import OrchestratorCIO
from equity_advisor.snapshot import build_snapshot, load_universe
from equity_advisor.verifier import verify
from equity_advisor.engine import valuation

CAP = os.path.join(ROOT, "raw_capture")
UNI = {s["symbol"]: s for s in load_universe()["stocks"]}
REQUIRED = ["TCS", "HDFCBANK", "RELIANCE", "BEL"]


@pytest.fixture(scope="module")
def adapter():
    return ScreenerCaptureAdapter(CAP)


def test_row_parser_keeps_signs_and_commas():
    lab, v = parse_row("Cash from Investing Activity + -1,807 -5,010 3,104")
    assert lab == "Cash from Investing Activity" and v == [-1807.0, -5010.0, 3104.0]
    p = parse_peer_line("Mazagon Dock Other similar companies 1,868 30.7 75,361 0.98% 346 -54% 2,446 -16% 36%")
    assert p["name"] == "Mazagon Dock" and p["pe"] == 30.7 and p["np_qtr"] == 346


@pytest.mark.parametrize("sym", REQUIRED)
def test_numbers_trace_back_to_raw_capture(adapter, sym):
    """Every annual figure used must appear verbatim in the captured row text."""
    c = adapter.get_company(UNI[sym])
    raw = open(os.path.join(CAP, f"{sym}.txt"), encoding="utf-8").read()
    for series in (c.annual.sales, c.annual.net_profit, c.annual.borrowings, c.annual.cfo):
        for v in series:
            if v is None:
                continue
            txt = f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.0f}"
            assert txt in raw, f"{sym}: {txt} not found in capture"
    assert c.quote.price and c.quote.market_cap_cr and len(c.price_close) >= 200


@pytest.mark.parametrize("sym", REQUIRED)
def test_end_to_end_brief_is_verified(adapter, sym):
    bench = adapter.get_benchmark()
    b = OrchestratorCIO().analyse(adapter.get_company(UNI[sym]), bench)
    assert b["verification"]["status"] in ("pass", "warn")
    assert not [ch for ch in b["verification"]["checks"] if ch["status"] == "fail"]
    sc = b["score"]
    assert 0 <= sc["total"] <= 100
    assert [p["max"] for p in sc["pillars"]] == [25, 25, 20, 15, 15]
    assert b["valuation"]["status"] in ("ok", "Not meaningful", "Data Unavailable")
    if UNI[sym].get("bfsi"):
        assert {s["key"] for s in sc["pillars"][0]["subs"]} == {"roe", "roa", "asset_quality"}


def test_known_values_tcs(adapter):
    """Hand-checked against the captured TCS rows."""
    b = OrchestratorCIO().analyse(adapter.get_company(UNI["TCS"]), adapter.get_benchmark())
    subs = {s["key"]: s for p in b["score"]["pillars"] for s in p["subs"]}
    # Revenue CAGR FY23 225,458 -> FY26 267,021
    assert subs["rev_cagr"]["value"] == pytest.approx(((267021 / 225458) ** (1 / 3) - 1) * 100, abs=1e-3)
    # ROCE (65,487 + 1,227) / (362 + 106,878 + 11,283)
    assert subs["roce"]["value"] == pytest.approx((65487 + 1227) / (362 + 106878 + 11283) * 100, abs=1e-3)
    # 6M: TCS 2097.90 (29 Jun) -> 2470.30; Nifty 23946.25 -> 25308.75
    rs = (2470.30 / 2097.90 - 1) * 100 - (25308.75 / 23946.25 - 1) * 100
    assert subs["rs6m"]["value"] == pytest.approx(rs, abs=1e-3)


def test_verifier_catches_tampering(adapter):
    c = adapter.get_company(UNI["TCS"])
    bench = adapter.get_benchmark()
    b = OrchestratorCIO().analyse(c, bench)
    bad = copy.deepcopy(b)
    bad["score"]["total"] = 99.0
    res = verify(c, bad, bench)
    assert res["status"] == "fail"
    bad2 = copy.deepcopy(b)
    bad2["score"]["pillars"][0]["subs"][0]["points"] = 50.0
    assert verify(c, bad2, bench)["status"] == "fail"


def test_dcf_is_deterministic_and_assumptions_exposed(adapter):
    c = adapter.get_company(UNI["TCS"])
    v1, v2 = valuation.valuation_outlook(c), valuation.valuation_outlook(c)
    assert v1 == v2
    base = v1["scenarios"]["base"]
    assert base["discount_rate_pct"] == 12 and base["terminal_growth_pct"] == 5
    assert v1["scenarios"]["bear"]["fair_value_per_share"] < base["fair_value_per_share"] < v1["scenarios"]["bull"]["fair_value_per_share"]


def test_snapshot_build(adapter, tmp_path):
    snap = build_snapshot(adapter, REQUIRED, log=lambda *_: None)
    assert {b["symbol"] for b in snap["companies"]} == set(REQUIRED)
    assert "SEBI" in snap["disclaimer"]
    json.dumps(snap)  # serialisable


# ------------------------------------------------------------ Yahoo adapter with a fake yfinance
class FakeTicker:
    def __init__(self, sym):
        cols = pd.to_datetime(["2023-03-31", "2024-03-31", "2025-03-31", "2026-03-31"])
        self.sym = sym
        self.info = {"longName": f"{sym} Ltd", "currentPrice": 100.0, "marketCap": 1e12, "trailingPE": 20.0,
                     "fiftyTwoWeekHigh": 120.0, "fiftyTwoWeekLow": 80.0, "bookValue": 40.0}
        self.income_stmt = pd.DataFrame({c: v for c, v in zip(cols, [
            [1e11, 2e10, 1e9, 2e9, 1.5e10, 1.1e10, 50.0], [1.1e11, 2.2e10, 1e9, 2e9, 1.6e10, 1.2e10, 55.0],
            [1.2e11, 2.4e10, 1e9, 2e9, 1.8e10, 1.35e10, 61.0], [1.33e11, 2.8e10, 1e9, 2e9, 2e10, 1.5e10, 68.0]])},
            index=["Total Revenue", "EBITDA", "Interest Expense", "Reconciled Depreciation", "Pretax Income",
                   "Net Income Common Stockholders", "Diluted EPS"])
        self.balance_sheet = pd.DataFrame({c: [6e10, 5e9, 1.2e11, 3e10] for c in cols},
                                          index=["Stockholders Equity", "Total Debt", "Total Assets", "Net PPE"])
        self.cashflow = pd.DataFrame({c: [1.3e10, 9e9] for c in cols}, index=["Operating Cash Flow", "Free Cash Flow"])
        qc = pd.to_datetime(["2026-06-30", "2026-09-30"])
        self.quarterly_income_stmt = pd.DataFrame({qc[0]: [3.4e10, 4e9], qc[1]: [3.5e10, 4.2e9]},
                                                  index=["Total Revenue", "Net Income Common Stockholders"])

    def history(self, period="2y", interval="1d", auto_adjust=False):
        idx = pd.bdate_range(end="2026-12-28", periods=300)
        return pd.DataFrame({"Close": [100 + i * 0.1 for i in range(300)]}, index=idx)


class FakeYF:
    Ticker = FakeTicker


def test_yahoo_adapter_maps_to_crore(tmp_path):
    ya = YahooAdapter(Cache(str(tmp_path / "c.sqlite")), pause_s=0, yf_module=FakeYF)
    c = ya.get_company({"symbol": "AAA", "sector": "Test", "tier": "Mid-cap", "peers": ["BBB", "CCC"]})
    assert c.annual.sales[-1] == pytest.approx(13300.0)       # 1.33e11 rupees = 13,300 Cr
    assert c.quote.market_cap_cr == pytest.approx(100000.0)
    assert c.annual.years[-1] == "Mar 2026" and len(c.peers) == 3
    b = OrchestratorCIO().analyse(c, ya.get_benchmark())
    assert b["verification"]["status"] in ("pass", "warn")
    assert b["score"]["pillars"][4]["score"] is not None      # momentum computed from 300 closes
