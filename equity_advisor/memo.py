"""1-page A4 research memo (PDF) for one stock, built only from its brief."""
from __future__ import annotations

import os
from typing import Any, Dict

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#1b365d")
MUTE = colors.HexColor("#5a6678")
LINE = colors.HexColor("#dde3ea")
SOFT = colors.HexColor("#eef2f7")
ST = {"good": colors.HexColor("#1f7a4d"), "watch": colors.HexColor("#9a6200"),
      "weak": colors.HexColor("#b42b2b"), "na": MUTE}
PILL = {"good": "Healthy", "watch": "Watch", "weak": "Weak", "na": "Data Unavailable"}
SHORT = {"financial": "Financial", "growth": "Growth", "valuation": "Valuation", "moat": "Moat", "momentum": "Momentum"}


def _t(s: Any) -> str:
    """Escape for reportlab's mini-markup; ₹ becomes Rs (base PDF fonts have no rupee sign)."""
    s = "" if s is None else str(s)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("₹", "Rs ")


def make_memo(b: Dict[str, Any], out_dir: str, disclaimer: str = "") -> str:
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{b['symbol']}-memo.pdf")
    body = ParagraphStyle("b", fontName="Helvetica", fontSize=9.2, leading=12.2)
    small = ParagraphStyle("s", parent=body, fontSize=7.6, leading=9.6, textColor=MUTE)
    h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=17, leading=20)
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=NAVY,
                        spaceBefore=7, spaceAfter=2)
    big = ParagraphStyle("big", parent=body, fontName="Helvetica-Bold", fontSize=30, leading=32, alignment=TA_RIGHT)
    sc, pr, v = b["score"], b["price"], b["valuation"]
    sig = b.get("signal") or {}
    w = b.get("why_consider") or {"sentences": [], "key_risk": ""}
    fz = b.get("forensic") or {"flags": [], "skipped": []}
    upd = (b.get("updated_at") or b.get("generated_at") or "")[:16].replace("T", " ")
    story = []
    head = Table([[
        [Paragraph(_t(f"{b['symbol']} · {b['sector']} · {b.get('size_band', '')}"), small),
         Paragraph(_t(b["name"]), h1),
         Paragraph("<b>" + _t(sc["verdict"]) + "</b>" + (f" · Signal: <b>{_t(sig.get('action'))}</b>" if sig else "")
                   + _t(f" · Price ₹{pr['price']:,.0f} · data as of {upd} UTC"), body)],
        [Paragraph(f"{sc['total']:.0f}", big), Paragraph("out of 100", ParagraphStyle("o", parent=small, alignment=TA_RIGHT))],
    ]], colWidths=[140 * mm, 40 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, NAVY),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [head]
    story += [Paragraph("Why consider this equity", h2)]
    story += [Paragraph(_t(x), body) for x in w["sentences"]]
    if w.get("key_risk"):
        story += [Paragraph("<b>Key risk to watch:</b> " + _t(w["key_risk"]), body)]
    if sig:
        story += [Paragraph(_t(sig.get("reason", "")), body)]
    story += [Paragraph("Five pillars", h2)]
    def pcell(p):
        val = "n/a" if p["score"] is None else f"{p['score']:.0f}"
        return Paragraph(f"<b>{SHORT[p['key']]}</b><br/>{val}/{p['max']}", body)
    pt = Table([[pcell(p) for p in sc["pillars"]]], colWidths=[36 * mm] * 5)
    pt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.white)]))
    story += [pt]
    story += [Paragraph("The ratios in plain words", h2)]
    rows = []
    for r in b.get("ratio_cards") or []:
        val = "n/a" if r["value"] is None else (f"{r['value']:.2f}x" if r["unit"] == "x" else f"{r['value']:.1f}%")
        rows.append([Paragraph(_t(r["label"]), body), Paragraph(f"<b>{val}</b>", body),
                     Paragraph(f"<font color='#{ST[r['status']].hexval()[2:]}'><b>{PILL[r['status']]}</b></font>", body),
                     Paragraph(_t(r["line"]), body)])
    rt = Table(rows, colWidths=[38 * mm, 18 * mm, 26 * mm, 98 * mm])
    rt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story += [rt]
    story += [Paragraph("1 to 3-year outlook", h2)]
    if v.get("status") == "ok":
        cells = [Paragraph(f"<b>{k.title()}</b> Rs {v['scenarios'][k]['fair_value_per_share']:,.0f} "
                           f"({v['scenarios'][k]['upside_pct']:+.0f}%)", body) for k in ("bear", "base", "bull")]
        cells.append(Paragraph(f"<b>Price</b> Rs {pr['price']:,.0f}", body))
        ot = Table([cells], colWidths=[45 * mm] * 4)
        ot.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.white)]))
        story += [ot]
    else:
        story += [Paragraph("Value range: Data Unavailable in the free feed.", body)]
    story += [Paragraph("Forensic status", h2)]
    if fz["flags"]:
        story += [Paragraph("<font color='#b42b2b'><b>" + _t(f["check"]) + ":</b></font> " + _t(f["text"]), body) for f in fz["flags"]]
    else:
        story += [Paragraph("<font color='#1f7a4d'><b>No Major Forensic Red Flags.</b></font>", body)]
    if fz.get("skipped"):
        story += [Paragraph("Skipped for lack of data: " + _t(", ".join(fz["skipped"])) + ".", small)]
    if b.get("lens"):
        story += [Paragraph(_t(b["lens"]["badge"]), h2)]
        story += [Paragraph(_t(f"{x['name']}: {x['detail']}"), body) for x in b["lens"].get("segments", [])]
    story += [Spacer(1, 6), Paragraph(_t(disclaimer or "Research tool, not SEBI-registered investment advice."), small)]
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm, bottomMargin=12 * mm,
                            title=f"{b['name']} research memo", author="Personal Equity Advisor")
    doc.build(story)
    return path
