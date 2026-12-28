"""Builds the timestamped JSON snapshot the UI renders."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .agents.agents import OrchestratorCIO
from .data.base import DataAdapter, DataUnavailable

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DISCLAIMER = ("AI-powered analytical research tool for personal use. Not investment advice and not from a "
              "SEBI-registered investment adviser or research analyst. Scores are mechanical outputs of a fixed "
              "rubric on free, delayed data that may be incomplete or wrong. Check the source and consult a "
              "SEBI-registered adviser before investing.")


def load_universe(path: Optional[str] = None, nifty200: bool = True) -> Dict[str, Any]:
    """The app's stock list: config/universe.json, widened to the Nifty 200 once that list was downloaded."""
    with open(path or os.path.join(HERE, "config", "universe.json"), encoding="utf-8") as fh:
        base = json.load(fh)
    if path is None and nifty200:
        from .nifty_universe import load_merged
        m = load_merged(base)
        if m:
            return m
    return base


def build_snapshot(adapter: DataAdapter, symbols: Optional[List[str]] = None,
                   universe: Optional[Dict[str, Any]] = None, log=print) -> Dict[str, Any]:
    universe = universe or load_universe()
    entries = [s for s in universe["stocks"] if symbols is None or s["symbol"] in symbols]
    bench = None
    try:
        bench = adapter.get_benchmark()
    except Exception as e:
        log(f"benchmark unavailable: {e}")
    cio = OrchestratorCIO()
    briefs, skipped = [], []
    for e in entries:
        try:
            c = adapter.get_company(e)
            b = cio.analyse(c, bench)
            briefs.append(b)
            log(f"{e['symbol']:<12} {b['score']['total']:>5}  {b['score']['verdict']:<18} verify={b['verification']['status']}")
        except DataUnavailable as ex:
            skipped.append({"symbol": e["symbol"], "reason": str(ex)})
        except Exception as ex:  # keep the run going, report honestly
            skipped.append({"symbol": e["symbol"], "reason": f"{type(ex).__name__}: {ex}"})
            log(f"{e['symbol']:<12} skipped: {ex}")
    briefs.sort(key=lambda b: b["score"]["total"], reverse=True)
    return {
        "app": "Personal Equity Advisor", "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_adapter": adapter.name,
        "benchmark": {"name": bench.name, "provenance": vars(bench.provenance),
                      "last": [bench.dates[-1], bench.close[-1]] if bench and bench.dates else None} if bench else None,
        "companies": briefs, "skipped": skipped, "disclaimer": DISCLAIMER,
        "rubric_version": "100-point v1 (user rubric, 28 Dec 2026)",
    }


def write_snapshot(snap: Dict[str, Any], out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "snapshot.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:  # write then swap, so the app never reads half a file
        json.dump(snap, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------ incremental build with progress
STATUS_FILE = "build_status.json"
STALE_S = 180   # a "running" status not touched for 3 minutes is treated as a dead build


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_status(out_dir: str) -> Dict[str, Any]:
    try:
        with open(os.path.join(out_dir, STATUS_FILE), encoding="utf-8") as fh:
            st = json.load(fh)
    except Exception:
        return {"running": False}
    if st.get("running"):
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(st.get("updated_at"))
            if age.total_seconds() > STALE_S:
                st["running"], st["stale"] = False, True
        except Exception:
            pass
    return st


def _write_json(path: str, obj: Any) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def app_version() -> str:
    try:
        with open(os.path.join(HERE, "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip()
    except Exception:
        return "unknown"


def _rate_limited(ex: Exception) -> bool:
    t = f"{type(ex).__name__} {ex}".lower()
    return any(k in t for k in ("ratelimit", "rate limit", "too many requests", "429"))


def build_incremental(adapter: DataAdapter, out_dir: str, universe: Optional[Dict[str, Any]] = None,
                      log=print, flush_every: int = 5, retries: int = 2, sleep=None) -> Dict[str, Any]:
    """Score every stock one by one, writing the snapshot every few stocks so the app can show
    progress and new cards while the build runs. Stocks that fail keep their earlier score."""
    import time as _t
    sleep = sleep or _t.sleep
    os.makedirs(out_dir, exist_ok=True)
    st = read_status(out_dir)
    if st.get("running"):
        log("Another build is already running; not starting a second one.")
        return {}
    universe = universe or load_universe()
    entries = universe["stocks"]
    snap_path = os.path.join(out_dir, "snapshot.json")
    prev = {}
    try:
        with open(snap_path, encoding="utf-8") as fh:
            prev = {c["symbol"]: c for c in json.load(fh).get("companies", [])}
    except Exception:
        pass
    status = {"running": True, "total": len(entries), "done": 0, "scored": 0, "failed": [],
              "started_at": _now(), "updated_at": _now(), "current": None, "source": adapter.name,
              "list": (universe.get("index_list") or {}).get("name") or "app list",
              "list_fetched_at": (universe.get("index_list") or {}).get("fetched_at")}
    status_path = os.path.join(out_dir, STATUS_FILE)
    _write_json(status_path, status)
    bench = None
    try:
        bench = adapter.get_benchmark()
    except Exception as e:
        log(f"benchmark unavailable: {e}")
    cio = OrchestratorCIO()
    fresh: Dict[str, Any] = {}
    skipped: List[Dict[str, str]] = []
    order = [e["symbol"] for e in entries]

    def snapshot(final: bool) -> Dict[str, Any]:
        comps = [fresh[s] if s in fresh else dict(prev[s], kept_from_earlier=True)
                 for s in order if s in fresh or s in prev]
        comps.sort(key=lambda b: b["score"]["total"], reverse=True)
        return {"app": "Personal Equity Advisor", "schema_version": 1, "generated_at": _now(),
                "data_adapter": adapter.name, "complete": final, "app_version": app_version(),
                "benchmark": {"name": bench.name, "provenance": vars(bench.provenance),
                              "last": [bench.dates[-1], bench.close[-1]] if bench.dates else None} if bench else None,
                "universe": {"total": len(entries), "list": status["list"], "list_fetched_at": status["list_fetched_at"]},
                "companies": comps, "skipped": skipped, "disclaimer": DISCLAIMER,
                "rubric_version": "100-point v1 (user rubric, 28 Dec 2026)"}

    for i, e in enumerate(entries):
        status.update(current=e["symbol"], updated_at=_now())
        _write_json(status_path, status)
        for attempt in range(retries + 1):
            try:
                c = adapter.get_company(e)
                b = cio.analyse(c, bench)
                fresh[e["symbol"]] = b
                log(f"{i + 1:>3}/{len(entries)} {e['symbol']:<12} {b['score']['total']:>5}  {b['score']['verdict']}")
                break
            except DataUnavailable as ex:
                skipped.append({"symbol": e["symbol"], "reason": str(ex)})
                break
            except Exception as ex:
                if _rate_limited(ex) and attempt < retries:
                    wait = 30 * (attempt + 1)
                    log(f"{e['symbol']}: the data source asked us to slow down; waiting {wait}s")
                    status.update(updated_at=_now(), note=f"Paused {wait}s: the data source asked to slow down")
                    _write_json(status_path, status)
                    sleep(wait)
                    continue
                skipped.append({"symbol": e["symbol"], "reason": f"{type(ex).__name__}: {ex}"})
                log(f"{e['symbol']:<12} skipped: {ex}")
                break
        status.pop("note", None)
        status.update(done=i + 1, scored=len(fresh), failed=[x["symbol"] for x in skipped], updated_at=_now())
        if (i + 1) % flush_every == 0 or i + 1 == len(entries):
            _write_json(snap_path, snapshot(final=i + 1 == len(entries)))
            status["snapshot_at"] = _now()
        _write_json(status_path, status)
    final = snapshot(final=True)
    _write_json(snap_path, final)
    status.update(running=False, current=None, finished_at=_now(), updated_at=_now(), snapshot_at=_now())
    _write_json(status_path, status)
    log(f"done: {len(fresh)} scored, {len(skipped)} skipped, written {snap_path}")
    return final
