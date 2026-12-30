"""Command line entry point.

  py cli.py run                        # one command: fresh data, then open the app in your browser
  py cli.py run --no-build             # open the app on the data you already have
  py cli.py build                      # the Nifty 200 plus config/universe.json, one by one with progress
  py cli.py build --refresh-list       # also download the official Nifty 200 list now (otherwise weekly)
  py cli.py build --symbols TCS BEL    # just these
  py cli.py build --source yahoo       # Yahoo for everything
  py cli.py build --source capture     # only the verbatim Screener captures in raw_capture/
  py cli.py rescore TCS BEL --out watch\\today.json   # re-score a watchlist into its own file
  py cli.py diff watch\\yesterday.json watch\\today.json  # list verdict changes only
  py cli.py compare HDFCBANK           # Yahoo vs Screener capture, sub-metric by sub-metric
  py cli.py check-symbols              # flag symbols (stocks and peers) Yahoo no longer knows
  py cli.py ppt TCS                    # TCS.pptx and TCS.ppsx (opens as a slide show) in output\\decks
  py cli.py commodities                # momentum cards for gold, silver, crude, gas, copper
  (build and run also refresh the separate crypto page: live free data, falling back to the shipped captures)

Sources: "hybrid" (default) takes fundamentals from the shipped Screener capture where one
exists and Yahoo prices on top, so a stock scores the same whichever feed it came from;
other stocks use Yahoo throughout.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from equity_advisor.snapshot import build_snapshot, write_snapshot, load_universe, build_incremental  # noqa: E402
from equity_advisor.data.factory import make_adapter, SOURCES  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--source", choices=SOURCES, default="hybrid")
    b.add_argument("--symbols", nargs="*")
    b.add_argument("--out", default=os.path.join(HERE, "output"))
    b.add_argument("--refresh-list", action="store_true", help="download the Nifty 200 list now, not weekly")
    rs = sub.add_parser("rescore")
    rs.add_argument("symbols", nargs="+")
    rs.add_argument("--source", choices=SOURCES, default="hybrid")
    rs.add_argument("--out", required=True, help="JSON file to write")
    df = sub.add_parser("diff")
    df.add_argument("old")
    df.add_argument("new")
    cp = sub.add_parser("compare")
    cp.add_argument("symbol")
    sub.add_parser("check-symbols")
    wu = sub.add_parser("watch-urls", help="price files an evening-watch run should save, one per line")
    wu.add_argument("--symbols", nargs="*")
    w = sub.add_parser("watch", help="evening watch: rescore with fresh Screener price files, print only changes")
    w.add_argument("--prices-dir", required=True)
    w.add_argument("--symbols", nargs="*")
    w.add_argument("--out-dir", default=os.path.join(HERE, "watch"))
    pp = sub.add_parser("ppt")
    pp.add_argument("symbols", nargs="+")
    pp.add_argument("--snapshot", default=os.path.join(HERE, "output", "snapshot.json"))
    sub.add_parser("commodities")
    r = sub.add_parser("run")
    r.add_argument("--no-build", action="store_true")
    r.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()

    if a.cmd == "run":
        return run(a)
    if a.cmd == "build":
        if a.symbols:
            snap = build_snapshot(make_adapter(a.source), [s.upper() for s in a.symbols])
            print("written:", write_snapshot(snap, a.out))
        else:
            uni = None
            if a.source == "capture":
                from equity_advisor.data.screener_capture import ScreenerCaptureAdapter
                have = set(ScreenerCaptureAdapter(os.path.join(HERE, "raw_capture")).available())
                uni = load_universe(nifty200=False)
                uni["stocks"] = [s for s in uni["stocks"] if s["symbol"] in have]
            else:
                from equity_advisor.nifty_universe import refresh
                uni = refresh(load_universe(nifty200=False), force=a.refresh_list)
            build_incremental(make_adapter(a.source), a.out, universe=uni)
            refresh_crypto(live=a.source != "capture")
    elif a.cmd == "rescore":
        snap = build_snapshot(make_adapter(a.source), [s.upper() for s in a.symbols])
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(snap, fh, ensure_ascii=False, indent=1)
        print("written:", a.out)
    elif a.cmd == "diff":
        from equity_advisor.watch import diff_files
        changes = diff_files(a.old, a.new)
        print(json.dumps(changes, indent=1, ensure_ascii=False) if changes else "No verdict changes.")
    elif a.cmd == "compare":
        from equity_advisor.watch import compare_sources
        print(compare_sources(a.symbol.upper()))
    elif a.cmd == "watch-urls":
        from equity_advisor.data.screener_capture import ScreenerCaptureAdapter
        ad = ScreenerCaptureAdapter(os.path.join(HERE, "raw_capture"))
        for sym in [s.upper() for s in a.symbols] if a.symbols else ad.available():
            sid = ad.meta(sym).get("screener_id")
            print(f"{sym} " + (f"https://www.screener.in/api/company/{sid}/chart/?q=Price&days=365" if sid else "NO_CAPTURE"))
        print("NIFTY https://www.screener.in/api/company/1272594/chart/?q=Price&days=365")
    elif a.cmd == "watch":
        evening_watch(a)
    elif a.cmd == "check-symbols":
        check_symbols()
    elif a.cmd == "ppt":
        from equity_advisor.deck import make_deck
        with open(a.snapshot, encoding="utf-8") as fh:
            snap = json.load(fh)
        by = {c["symbol"]: c for c in snap["companies"]}
        for s in a.symbols:
            s = s.upper()
            if s not in by:
                print(f"{s}: not in the snapshot, run a build first")
                continue
            print(*make_deck(by[s], os.path.join(HERE, "output", "decks"), snap.get("disclaimer", "")))
    elif a.cmd == "commodities":
        from equity_advisor.data.commodities import score_commodities
        print(json.dumps(score_commodities(), indent=1, default=str))


def refresh_crypto(live: bool = True):
    """Crypto tab: live free data (CoinPaprika, Binance, DeFiLlama, alternative.me), or the shipped captures."""
    try:
        from crypto_advisor.snapshot import build as crypto_build
        snap = None
        if live:
            try:
                snap = crypto_build("live")
            except Exception as e:
                print(f"Crypto live data unavailable ({type(e).__name__}); using the shipped captures.")
        if not snap or not snap.get("coins"):
            snap = crypto_build("capture")
        print(f"crypto: {len(snap['coins'])} coins, {snap['mode']} data as of {snap['as_of']}")
    except Exception as e:  # the stock app must still open
        print(f"Crypto snapshot not rebuilt ({type(e).__name__}: {e}); the last one stays.")


def check_symbols():
    """Ask Yahoo for each stock and peer symbol and list the ones it no longer serves."""
    import yfinance as yf
    uni = load_universe()["stocks"]
    syms = sorted({s["symbol"] for s in uni} | {p for s in uni for p in s.get("peers", [])})
    dead = []
    for s in syms:
        try:
            h = yf.Ticker(s + ".NS").history(period="5d")
            ok = h is not None and not h.empty
        except Exception:
            ok = False
        print(f"{s:<12} {'ok' if ok else 'NOT FOUND on Yahoo'}")
        if not ok:
            dead.append(s)
    print("\nAll symbols found." if not dead else f"\nNot found: {', '.join(dead)}. Update config/universe.json.")


def evening_watch(a):
    """Rescore the captured stocks with fresh price files, save today's result, print only what changed."""
    import glob
    from equity_advisor.data.screener_capture import ScreenerCaptureAdapter
    from equity_advisor.data.price_overlay import PriceOverlayAdapter, read_price_file
    from equity_advisor.watch import evening_changes, plain_lines
    cap = ScreenerCaptureAdapter(os.path.join(HERE, "raw_capture"))
    syms = [s.upper() for s in a.symbols] if a.symbols else cap.available()
    missing = [s for s in syms if s not in cap.available()]
    syms = [s for s in syms if s in cap.available()]
    latest = None
    for s in syms + ["NIFTY"]:
        f = os.path.join(a.prices_dir, f"{s}.json")
        if os.path.exists(f):
            d = read_price_file(f)[0][-1]
            latest = max(latest or d, d)
    uni = load_universe(nifty200=False)
    uni["stocks"] = [e for e in uni["stocks"] if e["symbol"] in syms]
    snap = build_snapshot(PriceOverlayAdapter(cap, a.prices_dir), syms, universe=uni, log=lambda *x: None)
    os.makedirs(a.out_dir, exist_ok=True)
    day = latest or snap["generated_at"][:10]
    prev = sorted(p for p in glob.glob(os.path.join(a.out_dir, "20*.json")) if os.path.basename(p)[:10] < day)
    path = os.path.join(a.out_dir, f"{day}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=1)
    print(f"PRICES_AS_OF {day}  SCORED {len(snap['companies'])}  SAVED {path}")
    if missing:
        print("NOT_CAPTURED " + " ".join(missing))
    if not prev:
        print("FIRST_RUN no earlier watch file to compare with")
        return
    with open(prev[-1], encoding="utf-8") as fh:
        old = json.load(fh)
    lines = plain_lines(evening_changes(old, snap))
    print(f"COMPARED_WITH {os.path.basename(prev[-1])}")
    print("\n".join(lines) if lines else "NO_CHANGES")


def background_build(log=print):
    """Nifty 200 list (weekly), then every stock one by one; the app shows progress meanwhile."""
    out = os.path.join(HERE, "output")
    try:
        from equity_advisor.nifty_universe import refresh
        uni = refresh(load_universe(nifty200=False), log=log)
        build_incremental(make_adapter("hybrid"), out, universe=uni, log=log)
    except Exception as e:  # never leave the user with no app
        log(f"Data refresh failed ({type(e).__name__}: {e}). The app keeps the data it already has.")
    refresh_crypto(live=True)


def run(a):
    """Open the app straight away on the data you have, and refresh the data in the background."""
    import threading
    import webbrowser
    import uvicorn
    from app.server import app
    url = f"http://127.0.0.1:{a.port}"
    if not a.no_build:
        print("Refreshing stock data in the background; the app shows progress and adds stocks as they finish.")
        threading.Thread(target=background_build, daemon=True).start()
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"App running at {url}  (keep this window open; press Ctrl+C to stop)")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
