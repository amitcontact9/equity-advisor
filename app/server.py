"""Local web app: python app/server.py  ->  http://127.0.0.1:8000

Serves the advisory UI, the latest snapshot, and on-demand live analysis of any
NSE symbol through the Yahoo adapter.
"""
import json
import re
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402

from equity_advisor.snapshot import load_universe, DISCLAIMER  # noqa: E402

app = FastAPI(title="Personal Equity Advisor")
from crypto_advisor.api import router as crypto_router  # noqa: E402  Crypto tab: /crypto
app.include_router(crypto_router)
SNAP = os.path.join(ROOT, "output", "snapshot.json")
try:
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as _fh:
        APP_VERSION = _fh.read().strip()
except OSError:
    APP_VERSION = "unknown"
NO_CACHE = {"Cache-Control": "no-store"}  # a new version always shows after an update
_adapters = {}


def adapter(force: bool = False):
    from equity_advisor.data.factory import make_adapter
    if force:
        return make_adapter("hybrid", force=True)
    if "hybrid" not in _adapters:
        _adapters["hybrid"] = make_adapter("hybrid")
    return _adapters["hybrid"]


def _entry(symbol: str):
    uni = {s["symbol"]: s for s in load_universe()["stocks"]}
    return uni.get(symbol, {"symbol": symbol, "name": symbol, "sector": "Unclassified", "tier": "Unclassified",
                            "themes": [], "peers": []})


def _save_into_snapshot(brief):
    """Keep a refreshed stock in output/snapshot.json so it survives a restart."""
    try:
        with open(SNAP, encoding="utf-8") as fh:
            snap = json.load(fh)
        snap["companies"] = [brief] + [c for c in snap["companies"] if c["symbol"] != brief["symbol"]]
        snap["companies"].sort(key=lambda b: b["score"]["total"], reverse=True)
        with open(SNAP, "w", encoding="utf-8") as fh:
            json.dump(snap, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


@app.get("/")
def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"), headers=NO_CACHE)


@app.get("/index.html")
def index_html():
    return FileResponse(os.path.join(HERE, "static", "index.html"), headers=NO_CACHE)


@app.get("/api/version")
def version():
    """Lets the launcher tell whether the running app is this copy of the app."""
    return {"app": "Personal Equity Advisor", "version": APP_VERSION, "folder": ROOT}


@app.get("/api/snapshot")
def snapshot():
    if not os.path.exists(SNAP):
        raise HTTPException(404, "No snapshot yet. Run: python cli.py build")
    with open(SNAP, encoding="utf-8") as fh:
        return JSONResponse(json.load(fh), headers=NO_CACHE)


@app.get("/api/build-status")
def build_status():
    """Progress of the background data build: scored X of Y, so the home screen can show it."""
    from equity_advisor.snapshot import read_status
    return JSONResponse(read_status(os.path.join(ROOT, "output")), headers=NO_CACHE)


@app.get("/api/news/{symbol}")
def news(symbol: str):
    """Recent headlines from Google News' free RSS, tagged by a fixed word list; never part of the score."""
    from equity_advisor.news import get_news
    name = symbol
    try:
        with open(SNAP, encoding="utf-8") as fh:
            name = next((c["name"] for c in json.load(fh)["companies"] if c["symbol"] == symbol.upper()), symbol)
    except Exception:
        pass
    name = re.sub(r"\s+(Ltd|Limited)\.?$", "", name, flags=re.I)
    return JSONResponse(get_news(symbol.upper(), name), headers=NO_CACHE)


@app.get("/api/learn-deck")
def learn_deck(show: int = 0):
    """The 'Your advisor in plain words' deck (PowerPoint, or the slide-show file)."""
    from equity_advisor.learn_deck import make_learn_deck
    out = os.path.join(ROOT, "output", "learn")
    pptx, ppsx = make_learn_deck(out)
    path = ppsx if show else pptx
    mt = ("application/vnd.openxmlformats-officedocument.presentationml.slideshow" if show
          else "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    return FileResponse(path, media_type=mt, filename=os.path.basename(path))


@app.get("/api/analyze/{symbol}")
def analyze(symbol: str):
    from equity_advisor.agents.agents import OrchestratorCIO
    symbol = symbol.upper().replace(".NS", "")
    try:
        ad = adapter()
        return OrchestratorCIO().analyse(ad.get_company(_entry(symbol)), ad.get_benchmark())
    except Exception as e:
        raise HTTPException(502, f"Could not analyse {symbol}: {e}")


@app.post("/api/refresh/{symbol}")
def refresh(symbol: str):
    """Bypass the cache, fetch fresh Yahoo data for one stock, re-score it and save it."""
    from equity_advisor.agents.agents import OrchestratorCIO
    symbol = symbol.upper().replace(".NS", "")
    try:
        ad = adapter(force=True)
        b = OrchestratorCIO().analyse(ad.get_company(_entry(symbol)), ad.get_benchmark())
    except Exception as e:
        raise HTTPException(502, f"Could not refresh {symbol}: {e}")
    _save_into_snapshot(b)
    return b


@app.get("/api/deck/{symbol}")
def deck(symbol: str, show: int = 0):
    """PowerPoint for one stock; show=1 gives the .ppsx that opens straight into the slide show."""
    from equity_advisor.deck import make_deck
    symbol = symbol.upper()
    with open(SNAP, encoding="utf-8") as fh:
        snap = json.load(fh)
    b = next((c for c in snap["companies"] if c["symbol"] == symbol), None)
    if b is None:
        raise HTTPException(404, f"{symbol} is not in the snapshot")
    pptx_path, ppsx_path = make_deck(b, os.path.join(ROOT, "output", "decks"), snap.get("disclaimer", ""))
    path = ppsx_path if show else pptx_path
    mt = ("application/vnd.openxmlformats-officedocument.presentationml.slideshow" if show else
          "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    return FileResponse(path, media_type=mt, filename=os.path.basename(path))


@app.get("/api/memo/{symbol}")
def memo(symbol: str):
    """1-page A4 research memo as a PDF."""
    from equity_advisor.memo import make_memo
    symbol = symbol.upper()
    with open(SNAP, encoding="utf-8") as fh:
        snap = json.load(fh)
    b = next((c for c in snap["companies"] if c["symbol"] == symbol), None)
    if b is None:
        raise HTTPException(404, f"{symbol} is not in the snapshot")
    path = make_memo(b, os.path.join(ROOT, "output", "memos"), snap.get("disclaimer", ""))
    return FileResponse(path, media_type="application/pdf", filename=os.path.basename(path))


@app.get("/api/commodities")
def commodities():
    from equity_advisor.data.commodities import score_commodities
    return {"items": score_commodities(), "disclaimer": DISCLAIMER}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
