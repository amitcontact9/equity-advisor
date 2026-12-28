"""'Your advisor in plain words': a short visual deck that explains the app without finance words.
Few words a slide, everyday examples and simple diagrams; the detail is in the speaker notes.
Makes a .pptx to keep and a .ppsx that opens straight into slide show mode."""
from __future__ import annotations

import os
from typing import Tuple

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

from .deck import (NAVY, INK, MUTE, SOFT, GOOD, WARN, BAD, WHITE, _text, _box, _pill, _header, _to_slideshow)
from pptx.dml.color import RGBColor

AMBER = RGBColor(0xC8, 0x8A, 0x12)
LIGHT = RGBColor(0xDD, 0xE6, 0xF2)


def _notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def _arrow(slide, x1, y1, x2, y2, color=NAVY):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(3)
    ln = c.line._get_or_add_ln()
    from pptx.oxml.ns import qn
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def _bars(slide, x, y, w, h, values, labels, colors, max_v=None, fmt="{:.0f}"):
    max_v = max_v or max(values)
    n = len(values)
    gap = 0.25
    bw = (w - gap * (n - 1)) / n
    for i, (v, lab) in enumerate(zip(values, labels)):
        bh = h * v / max_v
        bx = x + i * (bw + gap)
        _box(slide, bx, y + h - bh, bw, bh, fill=colors[i % len(colors)], shape=MSO_SHAPE.RECTANGLE)
        _text(slide, bx - 0.1, y + h - bh - 0.45, bw + 0.2, 0.4, fmt.format(v), 16, True, INK, PP_ALIGN.CENTER)
        _text(slide, bx - 0.2, y + h + 0.08, bw + 0.4, 0.6, lab, 13, False, MUTE, PP_ALIGN.CENTER)


def _card(slide, x, y, w, h, title, body, color=NAVY):
    _box(slide, x, y, w, h, fill=WHITE, line=LIGHT)
    _box(slide, x, y, 0.12, h, fill=color, shape=MSO_SHAPE.RECTANGLE)
    _text(slide, x + 0.3, y + 0.2, w - 0.45, 0.5, title, 18, True, INK)
    _text(slide, x + 0.3, y + 0.75, w - 0.45, h - 0.9, body, 14, False, MUTE)


def build() -> Presentation:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1 title
    s = prs.slides.add_slide(blank)
    _box(s, 0, 0, 13.333, 7.5, fill=NAVY, shape=MSO_SHAPE.RECTANGLE)
    _text(s, 0.9, 2.2, 11, 1.2, "Your advisor in plain words", 48, True, WHITE)
    _text(s, 0.9, 3.5, 11, 0.8, "How the app judges a company, with no finance words", 22, False, LIGHT)
    _text(s, 0.9, 6.6, 11, 0.5, "Research tool for personal use, not SEBI-registered investment advice", 12, False, LIGHT)
    _notes(s, "This deck explains every number and label in the Equity Advisor app using shop and household examples. "
              "The Learn tab in the app has the same explanations, filled in with any stock's own numbers.")

    # 2 report card
    s = prs.slides.add_slide(blank)
    _header(s, "A report card out of 100", "Five subjects, each with its own maximum marks")
    names = ["Healthy?", "Growing?", "Fair price?", "Hard to copy?", "Price trend?"]
    marks = [25, 25, 20, 15, 15]
    cols = [NAVY, GOOD, AMBER, RGBColor(0x6B, 0x4C, 0x9A), RGBColor(0x2E, 0x7D, 0x9A)]
    _bars(s, 1.2, 1.9, 10.8, 3.9, marks, names, cols, max_v=25, fmt="{:.0f} marks")
    _notes(s, "Financial health 25 points: is the business strong and not over-borrowed. Growth 25: are sales and profit "
              "rising. Valuation 20: is the price fair for what you get. Moat 15: is the business hard for rivals to copy. "
              "Momentum 15: is the share price trending up. If a number is missing from the free data, that test is left "
              "out and the subject is marked on the tests that could be done, never guessed and never given zero.")

    # 3 verdict ladder
    s = prs.slides.add_slide(blank)
    _header(s, "What the score means", "One line that says what to do next")
    bands = [(0, 35, "Avoid", BAD), (35, 50, "Watchlist", AMBER), (50, 65, "Hold", MUTE),
             (65, 80, "Accumulate", GOOD), (80, 100, "Strong Accumulate", RGBColor(0x14, 0x5C, 0x39))]
    x0, wtot = 0.8, 11.7
    for lo, hi, lab, col in bands:
        x = x0 + wtot * lo / 100
        w = wtot * (hi - lo) / 100
        _box(s, x, 2.6, w - 0.05, 1.1, fill=col, shape=MSO_SHAPE.RECTANGLE)
        _text(s, x, 2.75, w, 0.8, lab, 16, True, WHITE, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
        _text(s, x - 0.3, 3.8, 0.6, 0.4, str(lo), 13, False, MUTE, PP_ALIGN.CENTER)
    _text(s, x0 + wtot - 0.3, 3.8, 0.6, 0.4, "100", 13, False, MUTE, PP_ALIGN.CENTER)
    _text(s, 0.8, 4.8, 11.8, 1.2, ["Accumulate means: worth building up slowly, over time.",
                                   "Hold means: keep what you have, no hurry to add."], 18, False, INK)
    _notes(s, "80 to 100 Strong Accumulate, 65 to 79 Accumulate, 50 to 64 Hold, 35 to 49 Watchlist, below 35 Avoid. "
              "One extra rule: if the middle-case value of a share is more than 15% below today's price, the verdict is "
              "capped at Hold even if the score is high, because a good business can still be too expensive today.")

    # 4 healthy
    s = prs.slides.add_slide(blank)
    _header(s, "Is the business healthy?", "Three everyday questions")
    _card(s, 0.6, 1.7, 3.9, 4.3, "Return on capital", ["A tea stall cost ₹1,00,000.", "It earns ₹20,000 a year.",
                                                        "That is 20%: excellent."], GOOD)
    _card(s, 4.75, 1.7, 3.9, 4.3, "Debt to own money", ["A home with ₹20 lakh savings", "and a ₹5 lakh loan.",
                                                        "0.25: very safe."], NAVY)
    _card(s, 8.9, 1.7, 3.9, 4.3, "Interest cover", ["Salary ₹80,000 a month,", "EMIs ₹10,000.", "Covered 8 times: comfortable."],
          AMBER)
    _notes(s, "ROCE, return on capital employed: profit for every ₹100 the business uses, its own money plus loans. 20 or "
              "more earns full marks. Debt to equity: loans for every ₹1 of the owners' money; 0.25 or less is best, above 1 "
              "scores zero. Interest cover: how many times profit before interest and tax pays the yearly interest; 8 times "
              "or more is best. For banks these are replaced by return on equity, return on assets and bad loans.")

    # 5 cash backing
    s = prs.slides.add_slide(blank)
    _header(s, "Does profit turn into cash?", "Sales on paper are not money in the bank")
    _bars(s, 2.5, 1.9, 8.3, 3.6, [100, 60], ["Profit on paper", "Cash actually collected"], [NAVY, AMBER], fmt="₹{:.0f}")
    _text(s, 0.8, 6.2, 11.8, 0.6, "Below 60 out of 100 is a red flag", 20, True, BAD, PP_ALIGN.CENTER)
    _notes(s, "The app divides cash from the business by reported profit over 3 years. 1.0 means every rupee of profit came "
              "in as a rupee of cash. Below 0.6 means a lot of the profit is still owed by customers or tied up in stock, "
              "which is one of the four red-flag checks.")

    # 6 growth
    s = prs.slides.add_slide(blank)
    _header(s, "Is it growing?", "Average yearly growth over 3 years")
    _bars(s, 1.5, 1.9, 10.3, 3.6, [100, 110, 121, 133], ["Year 0", "Year 1", "Year 2", "Year 3"],
          [LIGHT, RGBColor(0xB5, 0xCB, 0xE6), RGBColor(0x7F, 0xA4, 0xD3), NAVY], fmt="₹{:.0f}")
    _text(s, 0.8, 6.2, 11.8, 0.6, "₹100 to ₹133 in 3 years = 10% a year", 20, True, INK, PP_ALIGN.CENTER)
    _notes(s, "Reports call this CAGR, the compound annual growth rate. The app uses it for sales (20% a year or more is full "
              "marks) and for profit (22% or more). It also checks whether the profit margin, the money kept from every "
              "₹100 of sales, is rising: a rise of 1.5 percentage points or more earns full marks.")

    # 7 fair price
    s = prs.slides.add_slide(blank)
    _header(s, "Is the price fair?", "P/E = how many years of profit you pay for")
    _box(s, 0.8, 1.8, 5.6, 3.9, fill=SOFT)
    _text(s, 1.1, 2.0, 5.0, 3.5, ["A shop costs ₹20 lakh", "and earns ₹1 lakh a year.", "", "P/E = 20 years"], 22, False, INK)
    _box(s, 6.9, 1.8, 5.6, 3.9, fill=SOFT)
    _text(s, 7.2, 2.0, 5.0, 3.5, ["Similar shops sell for 15.", "This one asks 20.", "",
                                  "1.33 times its peers: pricey"], 22, False, INK)
    _notes(s, "P/E vs peers divides the company's P/E by the middle P/E of the companies in its peer table. 0.85 or less is "
              "cheap, above 1.3 is expensive. PEG divides P/E by profit growth: a P/E of 20 with 20% growth is a PEG of 1, "
              "fair; the same price with 5% growth is a PEG of 4, expensive. Free cash flow yield is the cash left over per "
              "₹100 of the company's value, like rent from a flat. Banks are also valued by price to book: price against "
              "the owners' money in the books.")

    # 8 moat
    s = prs.slides.add_slide(blank)
    _header(s, "Is it hard to copy?", "Two sweet shops, same box, same price")
    _bars(s, 2.5, 1.9, 8.3, 3.4, [20, 15], ["Famous name keeps", "Rival keeps"], [GOOD, MUTE], fmt="₹{:.0f}")
    _text(s, 0.8, 6.1, 11.8, 0.8, "Keeping more from every ₹100 than rivals is a sign of a moat", 20, True, INK, PP_ALIGN.CENTER)
    _notes(s, "Moat, 15 points: margin compared with the peers' middle margin (3 points or more above earns full marks), "
              "spending on the future such as research, plants and new products, and whether the founders keep their shares "
              "without pledging them for loans.")

    # 9 trend
    s = prs.slides.add_slide(blank)
    _header(s, "Is the price trend healthy?", "Like checking this month's sales against the yearly average")
    pts = [(1.0, 5.6), (2.5, 5.2), (4.0, 5.3), (5.5, 4.6), (7.0, 4.2), (8.5, 3.6), (10.0, 3.3), (11.8, 2.6)]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.line.color.rgb, c.line.width = NAVY, Pt(4)
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(1.0), Inches(5.9), Inches(11.8), Inches(3.8))
    c.line.color.rgb, c.line.width = AMBER, Pt(3)
    _text(s, 9.2, 2.2, 3.5, 0.5, "Share price", 16, True, NAVY)
    _text(s, 9.6, 4.3, 3.5, 0.5, "Long average", 16, True, AMBER)
    _text(s, 0.8, 6.4, 11.8, 0.5, "Price above its averages = trend up", 20, True, INK, PP_ALIGN.CENTER)
    _notes(s, "Momentum, 15 points: price above its 50-day and 200-day averages (6 points), 6-month performance against the "
              "Nifty 50, the index of India's biggest companies (10% better or more is full marks), and RSI, a 0 to 100 gauge "
              "of recent buying: 50 to 68 is healthy, above 75 may have risen too fast, below 40 means sellers are in charge.")

    # 10 bear base bull
    s = prs.slides.add_slide(blank)
    _header(s, "What could one share be worth?", "Careful, middle and hopeful cases")
    _bars(s, 2.0, 1.9, 9.3, 3.6, [80, 110, 140], ["Bear (careful)", "Base (middle)", "Bull (hopeful)"], [BAD, NAVY, GOOD],
          max_v=150, fmt="₹{:.0f}")
    y = 1.9 + 3.6 * (1 - 100 / 150)
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(1.6), Inches(y), Inches(11.7), Inches(y))
    c.line.color.rgb, c.line.width = INK, Pt(2)
    _text(s, 11.75, y - 0.25, 1.4, 0.5, "Price ₹100", 14, True, INK)
    _notes(s, "Each case uses written-down assumptions that the app shows under Deep-Dive Audit. For most companies it adds "
              "up the cash the business may produce over the years, counting future rupees as worth less than today's. "
              "For banks it uses next year's profit times a fair P/E, averaged with next year's book value times a fair "
              "price-to-book. These are model estimates, not forecasts.")

    # 10b buy now or wait, stop-loss and how many shares
    s = prs.slides.add_slide(blank)
    _header(s, "Buy now, wait, and how many?", "Three numbers decided in advance")
    _box(s, 0.8, 1.9, 11.7, 1.0, fill=SOFT)
    zx0, zx1 = 4.2, 7.4
    _box(s, zx0, 1.9, zx1 - zx0, 1.0, fill=RGBColor(0xD9, 0xEF, 0xE2), shape=MSO_SHAPE.RECTANGLE)
    _text(s, zx0, 2.15, zx1 - zx0, 0.5, "Entry zone ₹1,400 – ₹1,590", 15, True, GOOD, PP_ALIGN.CENTER)
    _box(s, 9.6, 1.75, 0.08, 1.3, fill=NAVY, shape=MSO_SHAPE.RECTANGLE)
    _text(s, 8.8, 3.1, 1.8, 0.5, "Today ₹1,650", 14, True, NAVY, PP_ALIGN.CENTER)
    _box(s, 2.3, 1.75, 0.06, 1.3, fill=BAD, shape=MSO_SHAPE.RECTANGLE)
    _text(s, 1.4, 3.1, 1.9, 0.5, "Stop ₹1,480", 14, True, BAD, PP_ALIGN.CENTER)
    _card(s, 0.8, 4.0, 3.75, 2.6, "Above the zone", ["Wait for a lower price."], NAVY)
    _card(s, 4.8, 4.0, 3.75, 2.6, "Stop-loss", ["Where you would sell", "to keep a loss small."], BAD)
    _card(s, 8.8, 4.0, 3.75, 2.6, "How many shares", ["₹5,000 you'd accept losing", "÷ ₹160 drop to the stop", "= about 31 shares"], GOOD)
    _notes(s, "Entry zone: from the careful value (or the 200-day average, if higher) up to the middle value less a 10% "
              "cushion. Above it the model says wait; inside it, build a position in steps. Stop-loss: 1.5 times one "
              "month's normal swing below the price, or just under the 200-day average if that is closer. How many shares: "
              "the most you would accept losing on one stock divided by the drop to the stop, capped at 10% of your money "
              "in one stock and 35% in one sector, halved if a red flag fired. Figures on this slide are an example. "
              "The final call is always yours.")

    # 11 special rules
    s = prs.slides.add_slide(blank)
    _header(s, "Special rules and badges", "So that different kinds of business are judged fairly")
    items = [("Bank rule", "Lenders borrow to lend, so they are judged on returns and bad loans", NAVY),
             ("Power rule", "Big plant loans are fine if profit pays the interest every year", AMBER),
             ("Group lens", "Groups like Reliance are compared with their own history", RGBColor(0x6B, 0x4C, 0x9A)),
             ("Capped at Hold", "Good business, but priced over 15% above its model value", MUTE),
             ("Red flag", "Pledged shares, no cash, a debt jump, or profit without cash", BAD)]
    for i, (t, b, col) in enumerate(items):
        x = 0.6 + (i % 3) * 4.15
        yy = 1.7 + (i // 3) * 2.55
        _card(s, x, yy, 3.95, 2.3, t, b, col)
    _notes(s, "Missing data is never guessed: the test is left out and marked Data Unavailable. The red-flag checks are: "
              "founders pledging over 10% of their shares, cash from the business negative 2 years running, debt up more "
              "than 40% in a year (not for banks), and cash backing of profit below 0.6.")

    # 12 how to use
    s = prs.slides.add_slide(blank)
    _header(s, "How to use the app", "Three steps")
    for i, (t, b) in enumerate([("1. Look at the verdict", "Green is worth a closer look; red can wait"),
                                ("2. Read 'why consider'", "Two or three plain sentences and one risk"),
                                ("3. Check the ratio cards", "Each one says what the number means for you")]):
        _box(s, 0.8 + i * 4.1, 2.0, 3.8, 3.2, fill=SOFT)
        _text(s, 1.0 + i * 4.1, 2.2, 3.4, 0.8, t, 20, True, NAVY)
        _text(s, 1.0 + i * 4.1, 3.1, 3.4, 1.8, b, 16, False, INK)
        if i < 2:
            _arrow(s, 4.62 + i * 4.1, 3.6, 4.9 + i * 4.1, 3.6)
    _text(s, 0.8, 6.1, 11.8, 0.8, "A research tool, not advice. Check with a SEBI-registered adviser before investing.",
          14, False, MUTE, PP_ALIGN.CENTER)
    _notes(s, "Every number in the app shows where it came from and when. The Learn tab repeats these explanations with "
              "any stock's own figures. Download the 1-page memo or the stock's own deck from its card.")
    return prs


def make_learn_deck(out_dir: str) -> Tuple[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    pptx_path = os.path.join(out_dir, "advisor-in-plain-words.pptx")
    ppsx_path = os.path.join(out_dir, "advisor-in-plain-words.ppsx")
    build().save(pptx_path)
    _to_slideshow(pptx_path, ppsx_path)
    return pptx_path, ppsx_path
