"""python -m crypto_advisor build [--capture]   (live by default; --capture rebuilds from raw_capture/)"""
import sys

from .snapshot import build


def main(argv):
    mode = "capture" if "--capture" in argv else "live"
    try:
        snap = build(mode)
    except Exception as e:
        if mode == "live":
            print(f"Live fetch failed ({e}); rebuilding from the shipped captures instead.")
            snap = build("capture")
        else:
            raise
    print(f"{snap['mode']} snapshot as of {snap['as_of']}  (USD/INR {snap['context']['usd_inr']:.2f}, "
          f"Fear & Greed {snap['context']['fear_greed']})")
    for b in snap["coins"]:
        bad = [c["check"] for c in b["checks"] if not c["passed"] and c["level"] == "fail"]
        print(f"  {b['symbol']:5} {b['score']['total']:5.1f}  {b['score']['verdict']:18} "
              f"{'checks OK' if not bad else 'FAILED: ' + '; '.join(bad)}")
    for s in snap["skipped"]:
        print(f"  skipped {s['symbol']}: {s['reason']}")


if __name__ == "__main__":
    main(sys.argv[1:])
