"""One-click visual deck for a stock's advisory: a .pptx to edit and a .ppsx that opens
straight into slide show mode. Few words, big numbers, native (editable) charts.
Every figure comes from the stock's brief; nothing is added."""
from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
from typing import Any, Dict, Tuple

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt, Emu

NAVY = RGBColor(0x1B, 0x36, 0x5D)
INK = RGBColor(0x0F, 0x1B, 0x2D)
MUTE = RGBColor(0x5A, 0x66, 0x78)
SOFT = RGBColor(0xEE, 0xF2, 0xF7)
LINE = RGBColor(0xE2, 0xE7, 0xEE)
GOOD = RGBColor(0x1F, 0x7A, 0x4D)
WARN = RGBColor(0x9A, 0x62, 0x00)
BAD = RGBColor(0xB4, 0x2B, 0x2B)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
STATUS = {"good": GOOD, "watch": WARN, "weak": BAD, "na": MUTE}
PILL = {"good": "Healthy", "watch": "Watch", "weak": "Weak", "na": "Data Unavailable"}
ACTION = {"Buy": GOOD, "Wait": WARN, "Don't buy": BAD}
SHORT = {"financial": "Financial", "growth": "Growth", "valuation": "Valuation", "moat": "Moat", "momentum": "Momentum"}
FONT = "Calibri"


def _verdict_color(score: float) -> RGBColor:
    return GOOD if score >= 65 else NAVY if score >= 50 else WARN if score >= 35 else BAD


def _text(slide, x, y, w, h, text, size=16, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    lines = text if isinstance(text, list) else [text]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = line
        r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT
        r.font.color.rgb = color
    return tb


def _box(slide, x, y, w, h, fill=SOFT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.12
    s.shadow.inherit = False
    return s


def _pill(slide, x, y, text, color, size=14, w=None):
    w = w or max(1.2, 0.13 * len(text) + 0.5)
    s = _box(slide, x, y, w, 0.42, fill=color)
    tf = s.text_frame
    tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(size), True, FONT
    r.font.color.rgb = WHITE
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    return s


def _header(slide, title, sub=""):
    _box(slide, 0, 0, 13.333, 0.12, fill=NAVY, shape=MSO_SHAPE.RECTANGLE)
    _text(slide, 0.6, 0.35, 12, 0.7, title, 28, True, INK)
    if sub:
        _text(slide, 0.6, 0.95, 12, 0.45, sub, 14, False, MUTE)


def _footer(slide, b, disclaimer):
    _text(slide, 0.6, 7.0, 12.1, 0.35, f"{b['name']} · data as of {(b.get('updated_at') or b['generated_at'])[:10]} · "
          + (disclaimer or "Research tool, not SEBI-registered investment advice."), 9, False, MUTE)


def _style_chart(chart, legend=True):
    chart.has_title = False
    chart.font.size = Pt(12)
    chart.font.name = FONT
    chart.font.color.rgb = MUTE
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
    try:
        va = chart.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = LINE
        va.format.line.fill.background()
        chart.category_axis.format.line.color.rgb = LINE
    except Exception:
        pass


def _fy(y: str) -> str:
    return y.replace("Mar 20", "FY")


def build(b: Dict[str, Any], disclaimer: str = "") -> Presentation:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    sc, pr, f = b["score"], b["price"], b["financials"]

    # 1. Verdict
    s = prs.slides.add_slide(blank)
    _box(s, 0, 0, 13.333, 7.5, fill=WHITE, shape=MSO_SHAPE.RECTANGLE)
    _box(s, 0, 0, 0.25, 7.5, fill=NAVY, shape=MSO_SHAPE.RECTANGLE)
    _text(s, 0.8, 0.6, 8, 0.5, f"{b['symbol']} · {b['sector']} · {b.get('tier') or b.get('size_band')}", 16, False, MUTE)
    _text(s, 0.8, 1.05, 8, 1.2, b["name"], 40, True, INK)
    sig = b.get("signal") or {}
    _pill(s, 0.8, 2.45, sc["verdict"], _verdict_color(sc["total"]), 16)
    if sig:
        _pill(s, 0.8 + max(1.2, 0.13 * len(sc["verdict"]) + 0.5) + 0.2, 2.45, sig["action"], ACTION.get(sig["action"], NAVY), 16)
    if b.get("lens"):
        _text(s, 0.8, 3.0, 7.5, 0.4, b["lens"]["badge"], 14, True, NAVY)
    w = (b.get("why_consider") or {}).get("sentences", [])[:2]
    _text(s, 0.8, 3.5, 7.4, 1.8, w, 18, False, INK)
    risk = (b.get("why_consider") or {}).get("key_risk")
    if risk:
        _box(s, 0.8, 5.45, 7.4, 0.9, fill=RGBColor(0xFB, 0xF1, 0xDF))
        _text(s, 1.0, 5.55, 7.0, 0.75, ["Key risk to watch", risk], 13, False, WARN)
    # gauge as a doughnut
    cd = CategoryChartData()
    cd.categories = ["score", "rest"]
    cd.add_series("Score", (sc["total"], 100 - sc["total"]))
    gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(8.7), Inches(1.0), Inches(4.0), Inches(4.0), cd)
    ch = gf.chart
    ch.has_legend = False
    ch.has_title = False
    plot = ch.plots[0]
    pts = plot.series[0].points
    pts[0].format.fill.solid(); pts[0].format.fill.fore_color.rgb = _verdict_color(sc["total"])
    pts[1].format.fill.solid(); pts[1].format.fill.fore_color.rgb = SOFT
    _text(s, 8.7, 2.45, 4.0, 0.9, f"{sc['total']:.0f}", 54, True, INK, PP_ALIGN.CENTER)
    _text(s, 8.7, 3.35, 4.0, 0.4, "out of 100", 14, False, MUTE, PP_ALIGN.CENTER)
    _text(s, 8.7, 5.2, 4.0, 0.9, [f"Price ₹{pr['price']:,.0f}", f"52-week ₹{pr['low_52w']:,.0f} – ₹{pr['high_52w']:,.0f}"],
          14, False, MUTE, PP_ALIGN.CENTER)
    _footer(s, b, disclaimer)

    # 2. Five pillars
    s = prs.slides.add_slide(blank)
    _header(s, "Five-pillar score", "Share of each pillar's points earned")
    cd = CategoryChartData()
    cats = [SHORT[p["key"]] + f"  {0 if p['score'] is None else p['score']:.0f}/{p['max']}" for p in sc["pillars"]]
    cd.categories = cats
    cd.add_series("% of points", [0 if p["score"] is None else round(p["score"] / p["max"] * 100, 1) for p in sc["pillars"]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.6), Inches(1.5), Inches(8.2), Inches(5.2), cd)
    ch = gf.chart
    _style_chart(ch, legend=False)
    ch.value_axis.maximum_scale, ch.value_axis.minimum_scale = 100, 0
    ch.category_axis.reverse_order = True
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.has_data_labels = True
    plot.data_labels.number_format, plot.data_labels.number_format_is_linked = '0"%"', False
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    for i, p in enumerate(sc["pillars"]):
        r = None if p["score"] is None else p["score"] / p["max"]
        col = MUTE if r is None else GOOD if r >= 0.7 else WARN if r >= 0.4 else BAD
        pt = plot.series[0].points[i]
        pt.format.fill.solid(); pt.format.fill.fore_color.rgb = col
    strong = max((p for p in sc["pillars"] if p["score"] is not None), key=lambda p: p["score"] / p["max"])
    weakp = min((p for p in sc["pillars"] if p["score"] is not None), key=lambda p: p["score"] / p["max"])
    _box(s, 9.2, 1.7, 3.5, 2.2, fill=RGBColor(0xE6, 0xF4, 0xEC))
    _text(s, 9.4, 1.85, 3.1, 1.9, ["Strongest", SHORT[strong["key"]], f"{strong['score']:.0f} of {strong['max']}"], 18, True, GOOD)
    _box(s, 9.2, 4.2, 3.5, 2.2, fill=RGBColor(0xFB, 0xE9, 0xE9))
    _text(s, 9.4, 4.35, 3.1, 1.9, ["Weakest", SHORT[weakp["key"]], f"{weakp['score']:.0f} of {weakp['max']}"], 18, True, BAD)
    _footer(s, b, disclaimer)

    # 3. Ratio cards
    s = prs.slides.add_slide(blank)
    _header(s, "What the ratios mean for you", "Each number in everyday words")
    cards = b.get("ratio_cards") or []
    for i, r in enumerate(cards[:8]):
        col, row = i % 4, i // 4
        x, y = 0.6 + col * 3.1, 1.6 + row * 2.7
        _box(s, x, y, 2.9, 2.45, fill=WHITE, line=LINE)
        _text(s, x + 0.15, y + 0.1, 2.6, 0.4, r["label"], 12, True, MUTE)
        val = "n/a" if r["value"] is None else (f"{r['value']:.2f}x" if r["unit"] == "x" else f"{r['value']:.1f}%")
        _text(s, x + 0.15, y + 0.45, 2.6, 0.7, val, 30, True, INK)
        _text(s, x + 0.15, y + 1.15, 2.6, 0.35, PILL[r["status"]], 12, True, STATUS[r["status"]])
        _text(s, x + 0.15, y + 1.5, 2.6, 0.9, r["line"], 11, False, INK)
    _footer(s, b, disclaimer)

    # 4. Results
    s = prs.slides.add_slide(blank)
    _header(s, f"{len(f['years'])} years of results", "₹ crore, consolidated, fiscal years ending March")
    cd = CategoryChartData()
    cd.categories = [_fy(y) for y in f["years"]]
    cd.add_series("Revenue", [x or 0 for x in f["sales_cr"]])
    cd.add_series("Net profit", [x or 0 for x in f["net_profit_cr"]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.5), Inches(6.3), Inches(5.3), cd)
    _style_chart(gf.chart)
    for ser, col in zip(gf.chart.plots[0].series, (NAVY, GOOD)):
        ser.format.fill.solid(); ser.format.fill.fore_color.rgb = col
    gf.chart.value_axis.tick_labels.number_format, gf.chart.value_axis.tick_labels.number_format_is_linked = "#,##0", False
    cd = CategoryChartData()
    cd.categories = [_fy(y) for y in f["years"]]
    if b["is_bfsi"]:
        cd.add_series("Net margin %", [x for x in f["npm_pct"]])
    else:
        cd.add_series("Operating margin %", [x for x in f["opm_pct"]])
        cd.add_series("Net margin %", [x for x in f["npm_pct"]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(7.1), Inches(1.5), Inches(5.6), Inches(5.3), cd)
    _style_chart(gf.chart)
    for ser, col in zip(gf.chart.plots[0].series, (NAVY, GOOD)):
        ser.format.line.color.rgb = col
        ser.format.line.width = Pt(2.75)
        ser.smooth = False
    _footer(s, b, disclaimer)

    # 5. Outlook
    s = prs.slides.add_slide(blank)
    _header(s, "1 to 3-year outlook", "Fair value per share against today's price")
    v = b["valuation"]
    if v.get("status") == "ok":
        sc3 = v["scenarios"]
        cd = CategoryChartData()
        cd.categories = ["Bear", "Base", "Bull", "Price today"]
        cd.add_series("₹ per share", [sc3["bear"]["fair_value_per_share"], sc3["base"]["fair_value_per_share"],
                                      sc3["bull"]["fair_value_per_share"], pr["price"]])
        gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.6), Inches(1.5), Inches(7.0), Inches(5.3), cd)
        ch = gf.chart
        _style_chart(ch, legend=False)
        plot = ch.plots[0]
        plot.gap_width = 70
        plot.has_data_labels = True
        plot.data_labels.number_format, plot.data_labels.number_format_is_linked = '"₹"#,##0', False
        plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        for i, col in enumerate((BAD, NAVY, GOOD, INK)):
            pt = plot.series[0].points[i]
            pt.format.fill.solid(); pt.format.fill.fore_color.rgb = col
    else:
        _text(s, 0.6, 2.5, 7, 1.0, "Value range: Data Unavailable in the free feed", 20, True, MUTE)
    cats = (b["outlook"].get("catalysts") or ["None triggered by the rules"])[:3]
    risks = (b["outlook"].get("risks") or ["None triggered by the rules"])[:3]
    _box(s, 8.0, 1.5, 4.7, 2.5, fill=RGBColor(0xE6, 0xF4, 0xEC))
    _text(s, 8.2, 1.6, 4.3, 2.3, ["Catalysts"] + ["• " + x for x in cats], 13, False, GOOD)
    _box(s, 8.0, 4.25, 4.7, 2.5, fill=RGBColor(0xFB, 0xE9, 0xE9))
    _text(s, 8.2, 4.35, 4.3, 2.3, ["Risks"] + ["• " + x for x in risks], 13, False, BAD)
    _footer(s, b, disclaimer)

    # 6. Peers
    s = prs.slides.add_slide(blank)
    _header(s, "Against its peers", "Valued against its own 5-year history, peers for reference" if b.get("conglomerate")
            else f"Peer median P/E {b['peers'].get('peer_median_pe') or 0:.1f}")
    rows = b["peers"]["rows"][:7]
    tbl = s.shapes.add_table(len(rows) + 1, 5, Inches(0.6), Inches(1.6), Inches(12.1), Inches(0.5 * (len(rows) + 1))).table
    heads = ["Company", "P/E", "Market cap ₹Cr", "Net margin (last qtr)", "ROCE"]
    for j, h in enumerate(heads):
        cell = tbl.cell(0, j)
        cell.text = h
        cell.fill.solid(); cell.fill.fore_color.rgb = NAVY
        para = cell.text_frame.paragraphs[0]
        para.runs[0].font.size, para.runs[0].font.bold, para.runs[0].font.color.rgb = Pt(13), True, WHITE
    for i, p in enumerate(rows, start=1):
        vals = [p["name"], "—" if p["pe"] is None else f"{p['pe']:.1f}",
                "—" if p["market_cap_cr"] is None else f"{p['market_cap_cr']:,.0f}",
                "—" if p["net_margin_qtr_pct"] is None else f"{p['net_margin_qtr_pct']:.1f}%",
                "—" if p.get("roce_pct") is None else f"{p['roce_pct']:.0f}%"]
        for j, t in enumerate(vals):
            cell = tbl.cell(i, j)
            cell.text = t
            cell.fill.solid(); cell.fill.fore_color.rgb = SOFT if p["is_self"] else WHITE
            run = cell.text_frame.paragraphs[0].runs[0]
            run.font.size, run.font.bold, run.font.color.rgb = Pt(13), p["is_self"], INK
            if j:
                cell.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
    _footer(s, b, disclaimer)

    # 7. Forensic check, lens, disclaimer
    s = prs.slides.add_slide(blank)
    fz = b.get("forensic") or {"flags": [], "checks": []}
    _header(s, "Forensic check" + (" and conglomerate lens" if b.get("lens") else ""), fz.get("summary", ""))
    y = 1.6
    for chk in fz.get("checks", []):
        col = {"flag": BAD, "ok": GOOD, "skipped": MUTE}[chk["status"]]
        mark = {"flag": "Red flag", "ok": "Clear", "skipped": "Skipped"}[chk["status"]]
        _pill(s, 0.6, y, mark, col, 12, w=1.3)
        _text(s, 2.1, y - 0.02, 5.3, 0.9, [chk["check"], chk["detail"]], 12, False, INK)
        y += 1.15
    if b.get("lens"):
        L = b["lens"]
        _box(s, 7.7, 1.6, 5.0, 4.9, fill=SOFT)
        lines = [L["badge"]] + [f"{x['name']}: {x['detail']}" for x in L.get("segments", [])]
        _text(s, 7.9, 1.75, 4.6, 4.6, lines, 13, False, NAVY)
    sig = b.get("signal") or {}
    _text(s, 0.6, 6.3, 12.1, 0.6, f"Signal: {sig.get('action', '')}. {sig.get('reason', '')}", 13, True, INK)
    _footer(s, b, disclaimer)
    return prs


def _to_slideshow(pptx_path: str, ppsx_path: str) -> None:
    """Same file with the slide-show content type, so PowerPoint opens it straight into the show."""
    tmp = tempfile.mkdtemp()
    try:
        with zipfile.ZipFile(pptx_path) as zin, zipfile.ZipFile(ppsx_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    data = data.replace(b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
                                        b"application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml")
                zout.writestr(item, data)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def make_deck(b: Dict[str, Any], out_dir: str, disclaimer: str = "") -> Tuple[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    pptx_path = os.path.join(out_dir, f"{b['symbol']}.pptx")
    ppsx_path = os.path.join(out_dir, f"{b['symbol']}.ppsx")
    build(b, disclaimer).save(pptx_path)
    _to_slideshow(pptx_path, ppsx_path)
    return pptx_path, ppsx_path
