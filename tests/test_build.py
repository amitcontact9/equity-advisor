"""Nifty 200 list merge and the incremental build with progress (no network)."""
import json
import os

import pytest

from equity_advisor import nifty_universe as nu
from equity_advisor.snapshot import build_incremental, read_status
from equity_advisor.data.base import DataAdapter, DataUnavailable

HAS_CAP = os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "raw_capture", "TCS.txt"))

CSV200 = """Company Name,Industry,Symbol,Series,ISIN Code
Tata Consultancy Services Ltd.,Information Technology,TCS,EQ,INE467B01029
Infosys Ltd.,Information Technology,INFY,EQ,INE009A01021
Mphasis Ltd.,Information Technology,MPHASIS,EQ,INE356A01018
Canara Bank,Financial Services,CANBK,EQ,INE476A01022
Bank of Baroda,Financial Services,BANKBARODA,EQ,INE028A01039
Shriram Finance Ltd.,Financial Services,SHRIRAMFIN,EQ,INE721A01047
HDFC Life Insurance Company Ltd.,Financial Services,HDFCLIFE,EQ,INE795G01014
NHPC Ltd.,Power,NHPC,EQ,INE848E01016
"""
CSV100 = """Company Name,Industry,Symbol,Series,ISIN Code
Tata Consultancy Services Ltd.,Information Technology,TCS,EQ,INE467B01029
Infosys Ltd.,Information Technology,INFY,EQ,INE009A01021
Bank of Baroda,Financial Services,BANKBARODA,EQ,INE028A01039
HDFC Life Insurance Company Ltd.,Financial Services,HDFCLIFE,EQ,INE795G01014
"""
BASE = {"stocks": [{"symbol": "TCS", "name": "TCS", "sector": "IT Services", "tier": "Blue-chip", "themes": ["AI"],
                    "peers": ["INFY"]}]}


def merged():
    return nu.merge(BASE, nu.parse_constituents(CSV200), nu.parse_constituents(CSV100), "2026-12-28T10:00:00+00:00", "test")


def by(m):
    return {s["symbol"]: s for s in m["stocks"]}


def test_merge_keeps_hand_set_entries():
    m = by(merged())
    assert m["TCS"]["themes"] == ["AI"] and m["TCS"]["peers"] == ["INFY"]


def test_merge_tiers_sectors_and_rules():
    m = by(merged())
    assert m["INFY"]["tier"] == "Blue-chip" and m["MPHASIS"]["tier"] == "Mid-cap"
    assert m["INFY"]["sector"] == "IT Services"
    assert m["CANBK"]["sector"] == "Banks" and m["CANBK"]["bfsi"]
    assert m["SHRIRAMFIN"]["sector"] == "NBFC" and m["SHRIRAMFIN"]["bfsi"]
    assert m["HDFCLIFE"]["sector"] == "Insurance & Capital Markets" and not m["HDFCLIFE"].get("bfsi")
    assert m["NHPC"]["utility"]
    assert "CANBK" not in m["CANBK"]["peers"] and set(m["CANBK"]["peers"]) <= {"BANKBARODA", "SHRIRAMFIN"}
    assert "HDFCLIFE" not in m["CANBK"]["peers"]          # an insurer is not a bank's peer


def test_merge_records_source_and_date():
    il = merged()["index_list"]
    assert il["count"] == 8 and il["fetched_at"].startswith("2026-12-28")


class Fake(DataAdapter):
    name = "fake"

    def __init__(self, fail=(), rate_once=()):
        from tests.test_story import AD
        self.ad, self.fail, self.rate = AD, set(fail), set(rate_once)

    def get_company(self, e):
        if e["symbol"] in self.fail:
            raise RuntimeError("network down")
        if e["symbol"] in self.rate:
            self.rate.discard(e["symbol"])
            raise RuntimeError("Too Many Requests. Rate limited. Try after a while.")
        return self.ad.get_company(e)

    def get_benchmark(self):
        return self.ad.get_benchmark()


@pytest.mark.skipif(not HAS_CAP, reason="needs the shipped captures")
def test_incremental_build_progress_retry_and_keep(tmp_path):
    from tests.test_story import UNI, CAPTURED
    syms = CAPTURED[:4]
    uni = {"stocks": [UNI[s] for s in syms]}
    out = str(tmp_path)
    old = {"companies": [{"symbol": syms[1], "name": "old", "score": {"total": 1, "verdict": "Avoid"}}]}
    with open(os.path.join(out, "snapshot.json"), "w") as fh:
        json.dump(old, fh)
    waits = []
    snap = build_incremental(Fake(fail={syms[1]}, rate_once={syms[2]}), out, universe=uni, log=lambda *a: None,
                             flush_every=2, sleep=waits.append)
    st = read_status(out)
    assert st["running"] is False and st["done"] == 4 and st["scored"] == 3 and st["failed"] == [syms[1]]
    assert waits == [30]                                  # one polite pause after the rate limit
    got = {c["symbol"]: c for c in snap["companies"]}
    assert got[syms[1]].get("kept_from_earlier") and got[syms[1]]["name"] == "old"
    assert snap["complete"] and len(snap["companies"]) == 4


def test_build_refuses_to_run_twice(tmp_path):
    from datetime import datetime, timezone
    with open(os.path.join(tmp_path, "build_status.json"), "w") as fh:
        json.dump({"running": True, "updated_at": datetime.now(timezone.utc).isoformat()}, fh)
    class Nothing(DataAdapter):
        def get_company(self, e):
            raise AssertionError("must not fetch")

        def get_benchmark(self):
            raise AssertionError("must not fetch")
    assert build_incremental(Nothing(), str(tmp_path), universe={"stocks": []}, log=lambda *a: None) == {}


def test_stale_running_status_is_not_running(tmp_path):
    with open(os.path.join(tmp_path, "build_status.json"), "w") as fh:
        json.dump({"running": True, "updated_at": "2026-01-01T00:00:00+00:00"}, fh)
    assert read_status(str(tmp_path))["running"] is False


def test_learn_deck_and_slideshow(tmp_path):
    import zipfile
    from equity_advisor.learn_deck import make_learn_deck
    from pptx import Presentation
    pptx_path, ppsx_path = make_learn_deck(str(tmp_path))
    prs = Presentation(pptx_path)
    assert len(prs.slides) == 12
    assert all(s.has_notes_slide and s.notes_slide.notes_text_frame.text for s in prs.slides)
    with zipfile.ZipFile(ppsx_path) as z:
        assert b"slideshow.main+xml" in z.read("[Content_Types].xml")
