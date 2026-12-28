"""Small SQLite cache so repeated runs stay inside free-API rate limits."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any, Optional


class Cache:
    def __init__(self, path: str = "cache/market_cache.sqlite"):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, ts REAL, v TEXT)")
        self.db.commit()

    def get(self, key: str, max_age_s: float) -> Optional[Any]:
        row = self.db.execute("SELECT ts, v FROM kv WHERE k = ?", (key,)).fetchone()
        if row and time.time() - row[0] <= max_age_s:
            return json.loads(row[1])
        return None

    def put(self, key: str, value: Any) -> None:
        self.db.execute("REPLACE INTO kv (k, ts, v) VALUES (?, ?, ?)", (key, time.time(), json.dumps(value)))
        self.db.commit()
