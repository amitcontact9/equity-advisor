"""Story layer, conglomerate override and new capture sections, on the shipped Screener captures."""
import os
import pytest

from equity_advisor.data.screener_capture import ScreenerCaptureAdapter, parse_header
from equity_advisor.snapshot import load_universe
from equity_advisor.engine import scoring
from equity_advisor.agents.agents import OrchestratorCIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AD = ScreenerCaptureAdapter(os.path.join(ROOT, "raw_capture"))
UNI = {s["symbol"]: s for s in load_universe()["stocks"]}


def brief(sym):
    return OrchestratorCIO().analyse(AD.get_company(UNI[sym]), AD.get_benchmark())


def subs(b):
    return {s["key"]: s for p in b["score"]["pillars"] for s in p["subs"]}


def test_header_keeps_3m_stub_column():
    cols = parse_header("Mar 2018 3m Mar 2019 Mar 2020")
    assert "Mar 2018 3m" in cols and "Mar 2019" in cols


def test_reliance_uses_own_median_not_refiners():
    c = AD.get_company(UNI["RELIANCE"])
    assert c.conglomerate and c.own_pe_median_5y == pytest.approx(25.1)
    s = subs(brief("RELIANCE"))
    rel = s["pe_rel"]
    assert rel["inputs"]["own_pe_median_5y"] == pytest.approx(25.1)
    assert rel["value"] == pytest.approx(c.quote.pe_ttm / 25.1, rel=1e-3)
    assert "peer_median_pe_not_used" in rel["inputs"]
    assert s["margin_spread"]["status"] != "ok"  # excluded, pillar normalised


def test_non_conglomerate_still_uses_peer_median():
    s = subs(brief("TCS"))
    assert "own_pe_median_5y" not in s["pe_rel"]["inputs"]


def test_lens_only_for_conglomerates_and_sourced():
    r, t = brief("RELIANCE"), brief("TCS")
    assert t["lens"] is None
    L = r["lens"]
    assert L["badge"] == "Conglomerate / SOTP Lens" and len(L["segments"]) == 3
    assert "screener.in" in L["segment_source"]


def test_story_text_comes_from_numbers():
    b = brief("BEL")
    w = b["why_consider"]
    assert 2 <= len(w["sentences"]) <= 3 and w["key_risk"]
    cards = {c["key"]: c for c in b["ratio_cards"]}
    roce = subs(b)["roce"]["value"]
    assert f"₹{roce:,.0f}" in cards["roce"]["line"]
    assert all(c["status"] in ("good", "watch", "weak", "na") for c in b["ratio_cards"])


def test_bank_ratio_cards_use_bank_metrics():
    keys = [c["key"] for c in brief("ICICIBANK")["ratio_cards"]]
    assert keys[:3] == ["roe", "roa", "gnpa"]


def test_all_captured_stocks_build_and_verify():
    for sym in ["TCS", "INFY", "HDFCBANK", "ICICIBANK", "RELIANCE", "LT", "BHARTIARTL", "BEL",
                "TATAPOWER", "DIXON", "KPITTECH", "TATACOMM"]:
        b = brief(sym)
        assert 0 <= b["score"]["total"] <= 100
        assert b["verification"]["status"] in ("pass", "warn"), sym


# ---------------------------------------------------------------- v3 features
from equity_advisor.engine import forensic, story  # noqa: E402
from equity_advisor.watch import diff_snapshots  # noqa: E402


def test_hybrid_keeps_capture_fundamentals_and_takes_yahoo_prices(tmp_path):
    from equity_advisor.data.cache import Cache
    from equity_advisor.data.yahoo_adapter import YahooAdapter
    from equity_advisor.data.hybrid import HybridAdapter
    from tests.test_pipeline import FakeYF
    ya = YahooAdapter(Cache(str(tmp_path / "c.sqlite")), pause_s=0, yf_module=FakeYF)
    hy = HybridAdapter(AD, ya)
    cap = AD.get_company(UNI["TCS"])
    c = hy.get_company(UNI["TCS"])
    assert c.annual.net_profit == cap.annual.net_profit and c.annual.sales == cap.annual.sales
    assert c.quote.price == 100.0
    assert c.quote.pe_ttm == pytest.approx(cap.quote.pe_ttm * 100.0 / cap.quote.price)
    assert "rescaled" in c.provenance["quote"].note


def test_screener_fcf_equal_to_cfo_with_big_capex_is_not_used():
    c = AD.get_company(UNI["TATAPOWER"])
    assert c.annual.fcf[-1] is None and c.annual.fcf[-2] is None
    assert any("capex is missing" in w for w in c.warnings)


def test_utility_rule_replaces_plain_debt_bands():
    s = subs(brief("TATAPOWER"))["de"]
    assert "Utility" in s["label"] and s["points"] == 5.0
    assert s["inputs"]["debt_to_equity_info"] > 1.0


def test_forensic_flags_only_with_data():
    b = brief("BEL")
    names = {f["check"] for f in b["forensic"]["flags"]}
    assert "Cash backing of profit below 0.60x" in names
    assert "Promoter pledge above 10%" in b["forensic"]["skipped"]
    assert brief("HDFCBANK")["forensic"]["checks"][2]["status"] == "skipped"  # no debt-jump test for banks


def test_signal_rule():
    assert brief("ICICIBANK")["signal"]["action"] == "Buy"
    assert brief("BEL")["signal"]["action"] == "Wait"          # Accumulate, but a red flag fired
    assert brief("TATACOMM")["signal"]["action"] == "Don't buy"


def test_watch_diff_reports_only_changes():
    a = {"companies": [{"symbol": "X", "name": "X", "score": {"verdict": "Hold", "total": 60}, "signal": {"action": "Wait"}},
                       {"symbol": "Y", "name": "Y", "score": {"verdict": "Hold", "total": 60}, "signal": {"action": "Wait"}}]}
    b = {"companies": [{"symbol": "X", "name": "X", "score": {"verdict": "Accumulate", "total": 66}, "signal": {"action": "Buy", "reason": "r"}},
                       {"symbol": "Y", "name": "Y", "score": {"verdict": "Hold", "total": 61}, "signal": {"action": "Wait"}}]}
    ch = diff_snapshots(a, b)
    assert [x["symbol"] for x in ch] == ["X"] and ch[0]["verdict_to"] == "Accumulate"


def test_deck_and_slideshow(tmp_path):
    import zipfile
    from equity_advisor.deck import make_deck
    pptx_path, ppsx_path = make_deck(brief("RELIANCE"), str(tmp_path), "disclaimer")
    from pptx import Presentation
    assert len(Presentation(pptx_path).slides) == 7
    ct = zipfile.ZipFile(ppsx_path).read("[Content_Types].xml")
    assert b"slideshow.main+xml" in ct


def test_yahoo_bank_uses_gross_interest_income(tmp_path):
    import pandas as pd
    from equity_advisor.data.cache import Cache
    from equity_advisor.data.yahoo_adapter import YahooAdapter
    from tests.test_pipeline import FakeTicker

    class BankTicker(FakeTicker):
        def __init__(self, sym):
            super().__init__(sym)
            self.income_stmt.loc["Interest Income"] = [3e11, 3.2e11, 3.4e11, 3.6e11]
            self.income_stmt.loc["Operating Income"] = [1.6e10, 1.7e10, 1.9e10, 2.1e10]

    class BankYF:
        Ticker = BankTicker
    ya = YahooAdapter(Cache(str(tmp_path / "c.sqlite")), pause_s=0, yf_module=BankYF)
    c = ya.get_company({"symbol": "BNK", "sector": "Banks", "tier": "Blue-chip", "bfsi": True, "peers": []})
    assert c.annual.sales[-1] == pytest.approx(36000.0)               # gross interest income, as Screener
    n = ya.get_company({"symbol": "IND", "sector": "Test", "tier": "Mid-cap", "peers": []})
    assert n.annual.operating_profit[-1] == pytest.approx(2100.0 + 200.0)  # operating income + depreciation


def test_memo_is_one_page(tmp_path):
    from pypdf import PdfReader
    from equity_advisor.memo import make_memo
    path = make_memo(brief("RELIANCE"), str(tmp_path), "Not SEBI-registered advice")
    assert len(PdfReader(path).pages) == 1
