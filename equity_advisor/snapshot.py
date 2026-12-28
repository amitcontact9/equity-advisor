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


def load_universe(path: Optional[str] = None) -> Dict[str, Any]:
    with open(path or os.path.join(HERE, "config", "universe.json"), encoding="utf-8") as fh:
        return json.load(fh)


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
