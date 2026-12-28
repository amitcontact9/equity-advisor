"""Forensic red-flag checks. Each check runs only when its data exists; otherwise it is
reported as skipped, never as passed or failed."""
from __future__ import annotations

from typing import Any, Dict, List

from ..schema import CompanyData


def check(c: CompanyData, score: Dict[str, Any]) -> Dict[str, Any]:
    a = c.annual
    flags: List[Dict[str, str]] = []
    checks: List[Dict[str, str]] = []

    def add(name, status, detail, severity="amber"):
        checks.append({"check": name, "status": status, "detail": detail})
        if status == "flag":
            flags.append({"check": name, "severity": severity, "text": detail})

    # (a) promoter pledge > 10%
    pledge = next((s for p in score["pillars"] for s in p["subs"] if s["key"] == "pledge"), None)
    pv = pledge["inputs"].get("pledge_pct") if pledge else None
    if pv is None:
        add("Promoter pledge above 10%", "skipped", "Pledge data is not in the free feed")
    elif pv > 10:
        add("Promoter pledge above 10%", "flag", f"Promoters have pledged {pv:.1f}% of their shares, above the 10% comfort line", "red")
    else:
        add("Promoter pledge above 10%", "ok", f"Pledged {pv:.1f}%")

    # (b) negative operating cash flow two or more years running
    cfo = [(y, v) for y, v in zip(a.years, a.cfo) if v is not None]
    if len(cfo) < 2:
        add("Negative operating cash flow 2+ years", "skipped", "Fewer than 2 years of operating cash flow")
    else:
        run, worst = 0, 0
        for _, v in cfo:
            run = run + 1 if v < 0 else 0
            worst = max(worst, run)
        recent = [y for y, v in cfo[-3:] if v < 0]
        if worst >= 2 and recent:
            note = " (for a bank this often reflects loan growth running ahead of deposits)" if c.is_bfsi else ""
            add("Negative operating cash flow 2+ years", "flag",
                f"Operating cash flow was negative in {', '.join(recent)}{note}", "red")
        else:
            add("Negative operating cash flow 2+ years", "ok", "No two years running of negative operating cash flow")

    # (c) debt jump > 40% in the latest year, not for banks and NBFCs
    if c.is_bfsi:
        add("Debt up more than 40% in a year", "skipped", "Not applied to banks and NBFCs, whose borrowing is their raw material")
    else:
        b = [v for v in a.borrowings[-2:]] if len(a.borrowings) >= 2 else []
        if len(b) < 2 or None in b:
            add("Debt up more than 40% in a year", "skipped", "Borrowings for the last two years are not both available")
        elif b[0] <= 0 or b[0] < 0.02 * max(1.0, (a.equity[-1] or 0)):
            add("Debt up more than 40% in a year", "ok", "Borrowings were negligible a year earlier")
        else:
            jump = (b[1] / b[0] - 1) * 100
            if jump > 40:
                add("Debt up more than 40% in a year", "flag",
                    f"Borrowings rose {jump:.0f}% in {a.years[-1]}, from ₹{b[0]:,.0f} Cr to ₹{b[1]:,.0f} Cr")
            else:
                add("Debt up more than 40% in a year", "ok", f"Borrowings changed {jump:+.0f}% in {a.years[-1]}")

    # (d) 3Y CFO / PAT < 0.60
    cp = next((s for p in score["pillars"] for s in p["subs"] if s["key"] == "cfo_pat"), None)
    if c.is_bfsi:
        add("Cash backing of profit below 0.60x", "skipped", "Not meaningful for banks")
    elif not cp or cp["status"] != "ok":
        add("Cash backing of profit below 0.60x", "skipped", "3-year operating cash flow or profit not available")
    elif cp["value"] < 0.60:
        add("Cash backing of profit below 0.60x", "flag",
            f"Only ₹{cp['value'] * 100:.0f} of cash came in for every ₹100 of profit reported over 3 years")
    else:
        add("Cash backing of profit below 0.60x", "ok", f"{cp['value']:.2f}x over 3 years")

    return {"flags": flags, "checks": checks,
            "summary": ("No Major Forensic Red Flags" if not flags else
                        f"{len(flags)} forensic red flag{'s' if len(flags) > 1 else ''}"),
            "skipped": [x["check"] for x in checks if x["status"] == "skipped"]}
