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
CAPTURED = AD.available()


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


def test_no_signal_pill_in_briefs():
    assert "signal" not in brief("ICICIBANK")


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


def test_peer_median_matches_the_table_for_every_stock():
    from statistics import median
    for sym in CAPTURED:
        b = brief(sym)
        pes = [r["pe"] for r in b["peers"]["rows"] if not r["is_self"] and r["pe"] and r["pe"] > 0]
        assert b["peers"]["peer_median_pe"] == pytest.approx(median(pes)), sym


def test_icici_peer_median_is_the_table_median():
    b = brief("ICICIBANK")
    assert b["peers"]["peer_median_pe"] == pytest.approx(16.4)   # 11.9 14.5 16.3 | 16.5 24.2 26.2


def test_bank_value_uses_pe_and_pb_not_fcf():
    v = brief("ICICIBANK")["valuation"]
    assert "P/E" in v["method"] and "P/B" in v["method"]
    base = v["scenarios"]["base"]
    assert base["fair_value_per_share"] == pytest.approx((base["value_pe_route"] + base["value_pb_route"]) / 2, abs=0.2)
    i = v["inputs"]
    assert base["value_pe_route"] == pytest.approx(i["eps_ttm"] * (1 + base["eps_growth_pct"] / 100) * base["target_pe"], rel=0.01)


def test_guardrail_caps_at_hold():
    from equity_advisor.agents.agents import guardrail
    sc = {"total": 85.0, "verdict": "Strong Accumulate"}
    guardrail(sc, {"status": "ok", "scenarios": {"base": {"upside_pct": -20.0}}})
    assert sc["verdict"] == "Hold" and sc["guardrail"]["applied"] and sc["verdict_from_score"] == "Strong Accumulate"
    sc = {"total": 85.0, "verdict": "Strong Accumulate"}
    guardrail(sc, {"status": "ok", "reliability": "low", "scenarios": {"base": {"upside_pct": -60.0}}})
    assert sc["verdict"] == "Strong Accumulate" and not sc["guardrail"]["applied"]
    sc = {"total": 70.0, "verdict": "Accumulate"}
    guardrail(sc, {"status": "ok", "scenarios": {"base": {"upside_pct": -14.0}}})
    assert sc["verdict"] == "Accumulate"


def test_bank_margin_card_matches_peer_table():
    b = brief("ICICIBANK")
    card = next(r for r in b["ratio_cards"] if r["key"] == "margin")
    own = next(r for r in b["peers"]["rows"] if r["is_self"])
    assert card["value"] == pytest.approx(own["net_margin_qtr_pct"], abs=0.01)
    assert card["status"] == "good"   # highest margin of the banks in the table


def test_bank_peer_table_has_roe_and_pb_for_the_stock():
    own = next(r for r in brief("ICICIBANK")["peers"]["rows"] if r["is_self"])
    assert own["roe_pct"] and own["pb"] == pytest.approx(1647 / 540, abs=0.01)


def test_icici_entry_zone_and_stop_follow_the_stated_rules():
    b = brief("ICICIBANK")
    z, st, v = b["entry_zone"], b["stop_loss"], b["valuation"]["scenarios"]
    assert z["high"] == pytest.approx(v["base"]["fair_value_per_share"] * 0.9, abs=0.2)
    assert z["low"] == pytest.approx(max(v["bear"]["fair_value_per_share"], z["inputs"]["dma200"]), abs=0.2)
    assert z["where"] == "above"
    expect = max(st["inputs"]["volatility_stop"], st["inputs"]["dma_stop"] or 0)
    assert st["level"] == pytest.approx(min(expect, b["price"]["price"] * 0.97), abs=0.2)


def test_far_off_model_values_draw_no_paths_and_no_zone():
    b = brief("RELIANCE")
    assert b["projection"]["uses_model_values"] is False
    assert b["entry_zone"]["status"] == "Not meaningful"
    assert all("bear" not in p for p in b["projection"]["points"])


def test_scenario_lines_quote_the_model_values():
    b = brief("ICICIBANK")
    for k in ("bear", "base", "bull"):
        fv = b["valuation"]["scenarios"][k]["fair_value_per_share"]
        assert f"₹{fv:,.0f}" in b["scenario_lines"][k]


def test_analyst_targets_never_change_the_score():
    from equity_advisor.data.yahoo_adapter import analyst_from_info
    a = analyst_from_info({"targetMeanPrice": 2000, "targetLowPrice": 1500, "targetHighPrice": 2400,
                           "numberOfAnalystOpinions": 30, "recommendationKey": "strong_buy"}, "2026-12-28T00:00:00Z")
    assert a["mean"] == 2000 and a["consensus"] == "strong buy"
    c = AD.get_company(UNI["ICICIBANK"])
    s1 = OrchestratorCIO().analyse(c, AD.get_benchmark())["score"]["total"]
    c.analyst = a
    s2 = OrchestratorCIO().analyse(c, AD.get_benchmark())["score"]["total"]
    assert s1 == s2


def test_news_tags_and_parse():
    from equity_advisor.news import parse_rss, tag
    assert tag("BEL bags Rs 500 crore order") == "positive" and tag("Shares fall on probe") == "negative"
    xml = """<rss><channel><item><title>BEL wins order - ET</title><source url="x">ET</source>
      <pubDate>Sat, 27 Dec 2026 10:00:00 GMT</pubDate><link>https://news.example/a</link></item></channel></rss>"""
    it = parse_rss(xml)[0]
    assert it["title"] == "BEL wins order" and it["source"] == "ET" and it["tag"] == "positive"


def test_evening_watch_reports_verdict_change_and_zone_entry(tmp_path):
    import json as _j
    from equity_advisor.data.price_overlay import PriceOverlayAdapter
    from equity_advisor.data.screener_capture import parse_sections
    from equity_advisor.snapshot import build_snapshot
    from equity_advisor.watch import evening_changes, plain_lines
    for sym, name in (("ICICIBANK", "ICICIBANK"), ("NIFTY50", "NIFTY")):
        s = parse_sections(open(os.path.join(ROOT, "raw_capture", sym + ".txt"), encoding="utf-8").read())
        (tmp_path / f"{name}.json").write_text(" ".join(s["prices"]), encoding="utf-8")
    uni = {"stocks": [UNI["ICICIBANK"]]}
    day1 = build_snapshot(PriceOverlayAdapter(AD, str(tmp_path)), ["ICICIBANK"], universe=uni, log=lambda *a: None)
    f = tmp_path / "ICICIBANK.json"
    j = _j.loads(f.read_text(encoding="utf-8"))
    v = j["datasets"][0]["values"]
    v.append(["2026-12-29", f"{float(v[-1][1]) * 0.94:.2f}"])
    f.write_text(_j.dumps(j), encoding="utf-8")
    day2 = build_snapshot(PriceOverlayAdapter(AD, str(tmp_path)), ["ICICIBANK"], universe=uni, log=lambda *a: None)
    ch = evening_changes(day1, day2)
    assert len(ch) == 1 and ch[0]["entered_zone"]
    assert day2["companies"][0]["price"]["price"] == pytest.approx(float(v[-1][1]))
    assert "buying zone" in plain_lines(ch)[0]
    assert evening_changes(day2, day2) == []
