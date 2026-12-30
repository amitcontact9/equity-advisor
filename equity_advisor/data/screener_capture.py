"""Adapter for verbatim captures of Screener.in public company pages.

A capture file (raw_capture/<SYMBOL>.txt) holds the exact row text of each table
as shown on the public page, plus the JSON returned by the page's own price
chart endpoint. Nothing is retyped or estimated: this parser only splits the
rows into numbers. Rows whose number count does not match the column header
are rejected (left as None) rather than guessed.

This adapter exists because the cloud workspace that built the first snapshot
could not reach Yahoo Finance. On your own PC, the Yahoo adapter is the default.
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional, Any, Tuple

from ..schema import CompanyData, BenchmarkData, Quote, Annual, Peer, Provenance
from .base import DataAdapter, DataUnavailable

IGNORED_ROWS = {"Tax %", "Dividend Payout %", "CFO/EBITDA", "OPM %", "Financing Margin %", "Other Income",
                "Expenses", "Other Liabilities", "Total Liabilities", "Investments", "Other Assets",
                "Cash from Investing Activity", "Cash from Financing Activity", "Net Cash Flow",
                "FIIs", "DIIs", "Government", "Public", "No. of Shareholders"}
NUM_RE = re.compile(r"^-?[\d,]+(\.\d+)?%?$")
DASH = {"—", "-", "–"}


def _is_num(tok: str) -> bool:
    return bool(NUM_RE.match(tok))


def to_num(tok: str) -> Optional[float]:
    tok = tok.strip()
    if tok in DASH or tok == "":
        return None
    tok = tok.replace("₹", "").replace(",", "").replace("%", "").strip()
    try:
        return float(tok)
    except ValueError:
        return None


def parse_sections(text: str) -> Dict[str, List[str]]:
    sections: Dict[str, List[str]] = {}
    cur = None
    for line in text.splitlines():
        if line.startswith("@"):
            cur = line[1:].strip()
            sections[cur] = []
        elif cur is not None and line.strip():
            sections[cur].append(line.rstrip())
    return sections


def parse_kv(lines: List[str]) -> Dict[str, str]:
    out = {}
    for line in lines:
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def parse_header(line: str) -> List[str]:
    """'Mar 2015 Mar 2016 ... TTM' -> ['Mar 2015', ..., 'TTM']"""
    toks = line.split()
    cols, i = [], 0
    while i < len(toks):
        if toks[i] == "TTM":
            cols.append("TTM"); i += 1
        elif re.fullmatch(r"\d+m", toks[i]) and cols:
            # a part-year column such as "Mar 2018 3m": keep it as its own label
            cols[-1] = f"{cols[-1]} {toks[i]}"; i += 1
        else:
            cols.append(f"{toks[i]} {toks[i+1]}"); i += 2
    return cols


def parse_row(line: str) -> Tuple[str, List[Optional[float]]]:
    toks = line.split()
    j = len(toks)
    while j > 0 and (_is_num(toks[j - 1]) or toks[j - 1] in DASH):
        j -= 1
    label = " ".join(toks[:j]).replace(" +", "").strip()
    vals = [to_num(t) for t in toks[j:]]
    return label, vals


def table(lines: List[str]) -> Tuple[List[str], Dict[str, List[Optional[float]]], List[str]]:
    """Returns columns, rows{label: values aligned to columns or None}, warnings."""
    if not lines:
        return [], {}, ["table missing"]
    cols = parse_header(lines[0])
    rows, warns = {}, []
    for line in lines[1:]:
        label, vals = parse_row(line)
        if len(vals) == len(cols):
            rows[label] = vals
        else:
            rows[label] = None
            if label not in IGNORED_ROWS:
                warns.append(f"row '{label}' has {len(vals)} values for {len(cols)} columns; not used")
    return cols, rows, warns


def _pick(rows, *labels):
    for lab in labels:
        if lab in rows:
            return rows[lab]
    return None


def _fy_index(cols: List[str], n: int = 5) -> List[int]:
    fy = [i for i, c in enumerate(cols) if re.fullmatch(r"Mar \d{4}", c)]
    return fy[-n:]


def _take(vals, idx):
    if vals is None:
        return [None] * len(idx)
    return [vals[i] for i in idx]


def parse_peer_line(line: str) -> Optional[Dict[str, Any]]:
    toks = line.split()
    if len(toks) < 10:
        return None
    tail = toks[-9:]
    head = toks[:-9]
    name_toks = []
    for t in head:
        if _is_num(t) or t in DASH:
            break
        name_toks.append(t)
    name = re.sub(r"\s*Other similar compan(y|ies)\s*", " ", " ".join(name_toks)).strip()
    v = [to_num(t) for t in tail]
    return {"name": name, "cmp": v[0], "pe": v[1], "mcap": v[2], "np_qtr": v[4],
            "sales_qtr": v[6], "roce": v[8], "custom": [to_num(t) for t in head[len(name_toks):]]}


def parse_prices(lines: List[str]) -> Tuple[List[str], List[float]]:
    data = json.loads(" ".join(lines))
    vals = data["datasets"][0]["values"]
    return [d for d, _ in vals], [float(p) for _, p in vals]


class ScreenerCaptureAdapter(DataAdapter):
    name = "screener-capture"

    def __init__(self, capture_dir: str):
        self.capture_dir = capture_dir

    def meta(self, symbol: str) -> Dict[str, str]:
        try:
            return parse_kv(self._read(symbol).get("meta", []))
        except DataUnavailable:
            return {}

    def _read(self, symbol: str) -> Dict[str, List[str]]:
        path = os.path.join(self.capture_dir, f"{symbol}.txt")
        if not os.path.exists(path):
            raise DataUnavailable(f"no capture for {symbol}")
        with open(path, encoding="utf-8") as fh:
            return parse_sections(fh.read())

    def available(self) -> List[str]:
        if not os.path.isdir(self.capture_dir):
            return []
        return sorted(f[:-4] for f in os.listdir(self.capture_dir)
                      if f.endswith(".txt") and not f.startswith("NIFTY"))

    def get_company(self, entry: Dict[str, Any]) -> CompanyData:
        s = self._read(entry["symbol"])
        meta = parse_kv(s.get("meta", []))
        prov = Provenance(provider="screener.in public page (consolidated)",
                          url=meta.get("url", ""), fetched_at=meta.get("fetched_at", ""),
                          note=f"page time {meta.get('page_time', '')} IST")
        q = parse_kv(s.get("quote", []))
        hl = q.get("High / Low", "").replace("₹", "").split("/")
        quote = Quote(price=to_num(q.get("Current Price", "")),
                      market_cap_cr=to_num(q.get("Market Cap", "").replace("Cr.", "")),
                      pe_ttm=to_num(q.get("Stock P/E", "")),
                      high_52w=to_num(hl[0]) if len(hl) == 2 else None,
                      low_52w=to_num(hl[1]) if len(hl) == 2 else None,
                      book_value=to_num(q.get("Book Value", "")),
                      as_of=meta.get("page_time", ""))
        warns: List[str] = []
        pl_cols, pl, w = table(s.get("pl", [])); warns += w
        bs_cols, bs, w = table(s.get("bs", [])); warns += w
        cf_cols, cf, w = table(s.get("cf", [])); warns += w
        ip, ib, ic = _fy_index(pl_cols), _fy_index(bs_cols), _fy_index(cf_cols)
        years = [pl_cols[i] for i in ip]
        # align BS and CF on the same fiscal-year labels as P&L
        def align(cols, idx, vals):
            lab = {cols[i]: i for i in idx}
            if vals is None:
                return [None] * len(years)
            return [vals[lab[y]] if y in lab else None for y in years]
        eq_cap = align(bs_cols, ib, _pick(bs, "Equity Capital"))
        reserves = align(bs_cols, ib, _pick(bs, "Reserves"))
        equity = [a + b if a is not None and b is not None else None for a, b in zip(eq_cap, reserves)]
        annual = Annual(
            years=years,
            sales=_take(_pick(pl, "Sales", "Revenue"), ip),
            operating_profit=_take(_pick(pl, "Operating Profit"), ip),
            interest=_take(_pick(pl, "Interest"), ip),
            depreciation=_take(_pick(pl, "Depreciation"), ip),
            pbt=_take(_pick(pl, "Profit before tax"), ip),
            net_profit=_take(_pick(pl, "Net Profit"), ip),
            eps=_take(_pick(pl, "EPS in Rs"), ip),
            equity=equity,
            borrowings=align(bs_cols, ib, _pick(bs, "Borrowings", "Borrowing")),
            total_assets=align(bs_cols, ib, _pick(bs, "Total Assets")),
            fixed_assets=align(bs_cols, ib, _pick(bs, "Fixed Assets")),
            cwip=align(bs_cols, ib, _pick(bs, "CWIP")),
            cfo=align(cf_cols, ic, _pick(cf, "Cash from Operating Activity")),
            fcf=align(cf_cols, ic, _pick(cf, "Free Cash Flow")),
        )
        # Screener's "Free Cash Flow" falls back to CFO when it has no capex line for a year.
        # Where FCF equals CFO although investing outflows are large, the capex is missing:
        # mark that year's FCF unavailable instead of overstating it.
        cfi = align(cf_cols, ic, _pick(cf, "Cash from Investing Activity"))
        for i, (o, f_, inv) in enumerate(zip(annual.cfo, annual.fcf, cfi)):
            if o is not None and f_ is not None and inv is not None and o > 0 and abs(f_ - o) < 0.5 \
                    and inv < -0.25 * o:
                annual.fcf[i] = None
                warns.append(f"Free cash flow {years[i]} not used: Screener shows it equal to operating cash "
                             f"flow while investing outflow was {inv:,.0f} Cr, so capex is missing")
        ttm_idx = pl_cols.index("TTM") if "TTM" in pl_cols else None
        sales_row = _pick(pl, "Sales", "Revenue")
        np_row = _pick(pl, "Net Profit")
        # shareholding
        sh_lines = s.get("sh", [])
        pq, pp = [], []
        if sh_lines:
            sh_cols, sh, w = table(sh_lines); warns += w
            prom = sh.get("Promoters")
            if prom:
                pq, pp = sh_cols, prom
        # peers
        peers: List[Peer] = []
        for line in s.get("peers", []):
            p = parse_peer_line(line)
            if not p:
                continue
            is_self = (p["mcap"] is not None and quote.market_cap_cr is not None
                       and abs(p["mcap"] - quote.market_cap_cr) < 1)
            peers.append(Peer(name=p["name"], pe=p["pe"], market_cap_cr=p["mcap"],
                              np_qtr_cr=p["np_qtr"], sales_qtr_cr=p["sales_qtr"],
                              roce_pct=p["roce"], is_self=is_self))
        own = next((p for p in peers if p.is_self), None)
        if own is None:
            warns.append("own row not found in peer table")
        med_pe, med_note = None, ""
        if s.get("peer_median"):
            line = s["peer_median"][0]
            toks = line.split()
            med_pe = to_num(toks[-8])
            m = re.search(r"Median:\s*(\d+)\s*Co", line)
            med_note = f"Screener peer median of {m.group(1)} companies" if m else "Screener peer median"
        extra = parse_kv(s.get("extra", []))
        # own 5-year PE history (used for the conglomerate / SOTP lens)
        own_med, own_note = None, ""
        peh = parse_kv(s.get("pe_history", []))
        m = re.search(r"Median PE\s*=\s*([\d.]+)", peh.get("label", ""))
        if m:
            own_med = float(m.group(1))
            own_note = f"Screener 5-year median of weekly consolidated PE ({peh.get('window', '').split(' (')[0]})"
        segs, seg_note, seg_src = [], "", ""
        if s.get("segments"):
            for line in s["segments"]:
                if line.startswith("line:"):
                    nm, _, det = line[5:].strip().partition("|")
                    segs.append({"name": nm.strip(), "detail": det.strip()})
                elif line.startswith("revenue_split:"):
                    seg_note = line.split(":", 1)[1].strip()
                elif line.startswith("source:"):
                    seg_src = line.split(":", 1)[1].strip()
        c = CompanyData(
            symbol=entry["symbol"], yahoo_ticker=entry["symbol"] + ".NS",
            name=meta.get("name", entry.get("name", entry["symbol"])),
            sector=entry.get("sector", ""), tier=entry.get("tier", ""),
            themes=entry.get("themes", []), is_bfsi=bool(entry.get("bfsi")),
            about=" ".join(s.get("about", [])), quote=quote, annual=annual,
            ttm_sales=sales_row[ttm_idx] if (sales_row and ttm_idx is not None) else None,
            ttm_net_profit=np_row[ttm_idx] if (np_row and ttm_idx is not None) else None,
            qtr_sales=own.sales_qtr_cr if own else None,
            qtr_net_profit=own.np_qtr_cr if own else None,
            promoter_quarters=pq, promoter_pct=pp,
            gnpa_pct=to_num(extra["GNPA %"]) if "GNPA %" in extra else None,
            rnd_pct_sales=to_num(extra["R&D % Sales"]) if "R&D % Sales" in extra else None,
            car_pct=to_num(extra["CAR %"]) if "CAR %" in extra else None,
            conglomerate=bool(entry.get("conglomerate")),
            utility=bool(entry.get("utility")),
            own_pe_median_5y=own_med, own_pe_median_note=own_note,
            segments=segs, segment_note=seg_note, segment_source=seg_src,
            peers=peers, peer_median_pe=med_pe, peer_median_note=med_note,
            warnings=warns,
        )
        c.price_dates, c.price_close = parse_prices(s.get("prices", []))
        for k in ("quote", "annual", "peers", "shareholding", "about"):
            c.provenance[k] = prov
        c.provenance["prices"] = Provenance(
            provider="screener.in price chart endpoint (NSE closes)",
            url=f"https://www.screener.in/api/company/{meta.get('screener_id')}/chart/?q=Price&days=300",
            fetched_at=meta.get("fetched_at", ""))
        return c

    def get_benchmark(self) -> BenchmarkData:
        path = os.path.join(self.capture_dir, "NIFTY50.txt")
        with open(path, encoding="utf-8") as fh:
            s = parse_sections(fh.read())
        meta = parse_kv(s["meta"])
        d, c = parse_prices(s["prices"])
        return BenchmarkData(name="Nifty 50", dates=d, close=c,
                             provenance=Provenance(provider="screener.in price chart endpoint (NSE closes)",
                                                   url=meta.get("url", ""), fetched_at=meta.get("fetched_at", ""),
                                                   note=meta.get("note", "")))
