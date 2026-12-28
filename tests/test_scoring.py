"""Rubric boundary tests on hand-built inputs (synthetic numbers, never shown in the app)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from equity_advisor.schema import CompanyData, Annual, Quote, Peer
from equity_advisor.engine import scoring
from equity_advisor.engine.indicators import cagr, rsi_wilder, sma


def make(**kw):
    a = Annual(years=["Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025", "Mar 2026"],
               sales=[100, 110, 121, 133.1, 146.41], operating_profit=[20, 22, 24.2, 26.62, 29.28],
               interest=[1, 1, 1, 1, 1], depreciation=[2] * 5, pbt=[19] * 5, net_profit=[10, 11, 12.1, 13.31, 14.641],
               eps=[10, 11, 12.1, 13.31, 14.641], equity=[100] * 5, borrowings=[10] * 5, total_assets=[200] * 5,
               fixed_assets=[50] * 5, cwip=[0] * 5, cfo=[12] * 5, fcf=[8] * 5)
    for k, v in kw.pop("annual", {}).items():
        setattr(a, k, v)
    c = CompanyData(symbol="X", yahoo_ticker="X.NS", name="X", sector="s", tier="Blue-chip", annual=a,
                    quote=Quote(price=100, market_cap_cr=1000, pe_ttm=10), **kw)
    return c


def subs(c, pillar):
    return {s["key"]: s for s in getattr(scoring, f"pillar_{pillar}")(c)}


@pytest.mark.parametrize("pbt,pts", [(29, 8), (21, 8), (17, 6), (12, 3), (9, 0)])
def test_roce_bands(pbt, pts):
    # capital employed 110; ROCE = (pbt+1)/110
    c = make(annual={"pbt": [pbt] * 5})
    assert subs(c, "financial")["roce"]["points"] == pts


@pytest.mark.parametrize("debt,pts", [(25, 7), (26, 5), (60, 5), (61, 2), (100, 2), (101, 0)])
def test_de_bands(debt, pts):
    c = make(annual={"borrowings": [debt] * 5})
    assert subs(c, "financial")["de"]["points"] == pts


def test_debt_free_gets_full_interest_cover():
    c = make(annual={"borrowings": [0] * 5, "interest": [0] * 5})
    s = subs(c, "financial")["icr"]
    assert s["points"] == 5 and s["inputs"]["debt_free"] is True


def test_cagr_and_growth_bands():
    assert round(cagr(100, 133.1, 3), 4) == 10.0
    g = subs(make(), "growth")
    assert g["rev_cagr"]["points"] == 4          # 10% sits in the 8-13.9% band
    assert g["pat_cagr"]["points"] == 4          # exactly 10% sits in the 10-14.9% band
    assert g["margin_exp"]["points"] == 3        # flat margin -> -50..+149 bps band


def test_cagr_undefined_for_loss_base():
    assert cagr(-5, 10, 3) is None
    c = make(annual={"net_profit": [1, -2, 3, 4, 5]})
    s = subs(c, "growth")["pat_cagr"]
    assert s["status"] == scoring.UNAVAILABLE and s["points"] is None


def test_missing_metric_normalises_pillar():
    c = make()
    c.qtr_sales, c.qtr_net_profit = None, None     # margin spread unavailable
    c.promoter_pct = []                            # holding unavailable, pledge unavailable
    res = scoring.score_company(c, None)
    moat = next(p for p in res["pillars"] if p["key"] == "moat")
    assert moat["available_max"] == 5             # only innovation left
    assert moat["normalised"] is True
    assert moat["score"] == pytest.approx(moat["earned_raw"] / 5 * 15)
    statuses = {s["key"]: s["status"] for s in moat["subs"]}
    assert statuses["margin_spread"] == scoring.UNAVAILABLE


def test_whole_pillar_missing_rescales_total():
    c = make()
    res = scoring.score_company(c, None)           # no prices -> momentum pillar unavailable
    mom = next(p for p in res["pillars"] if p["key"] == "momentum")
    assert mom["score"] is None
    usable = [p for p in res["pillars"] if p["score"] is not None]
    assert res["total"] == pytest.approx(sum(p["score"] for p in usable) / 85 * 100, abs=0.06)


@pytest.mark.parametrize("score,verdict", [(80, "Strong Accumulate"), (79.9, "Accumulate"), (65, "Accumulate"),
                                           (64.9, "Hold"), (50, "Hold"), (49.9, "Watchlist"), (35, "Watchlist"),
                                           (34.9, "Avoid")])
def test_verdicts(score, verdict):
    assert scoring.verdict_for(score) == verdict


def test_bfsi_override_replaces_pillar_one():
    c = make(is_bfsi=True, gnpa_pct=1.2)
    s = subs(c, "financial")
    assert set(s) == {"roe", "roa", "asset_quality"}
    assert sum(x["max"] for x in s.values()) == 25
    assert s["asset_quality"]["points"] == 7
    v = subs(c, "valuation")
    assert "pb_rel" in v and v["pb_rel"]["status"] == scoring.UNAVAILABLE


def test_peg_negative_growth_scores_zero():
    c = make(annual={"eps": [10, 12, 11, 10, 9]})
    s = subs(c, "valuation")["peg"]
    assert s["points"] == 0 and s["value"] <= 0


def test_pe_vs_peer_uses_the_peer_table_not_a_source_median():
    # a source's sector median (12.5) must be ignored: the median comes from the peers shown, self excluded
    c = make(peer_median_pe=12.5, peers=[Peer(name="SELF", pe=999, is_self=True), Peer(name="A", pe=10),
                                         Peer(name="B", pe=14), Peer(name="C", pe=30)])
    s = subs(c, "valuation")["pe_rel"]
    assert s["inputs"]["peer_median_pe"] == pytest.approx(14)
    assert s["value"] == pytest.approx(10 / 14, abs=0.001)


def test_rsi_and_sma():
    up = [float(i) for i in range(1, 40)]
    assert rsi_wilder(up) == 100.0
    assert sma([1, 2, 3, 4], 2) == 3.5
    assert sma([1], 2) is None


def test_every_sub_shows_input_formula_points():
    c = make()
    res = scoring.score_company(c, None)
    for p in res["pillars"]:
        for s in p["subs"]:
            assert s["formula"] and isinstance(s["inputs"], dict) and s["bands"]
            assert (s["points"] is None) == (s["status"] != "ok")
