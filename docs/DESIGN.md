# Personal Equity Advisor: design blueprint and architecture

## Step 0: UX benchmark (what we borrow, what we avoid)

This benchmark is based on how these apps are generally known to work; the screens were not re-checked for this build.

| App | What it does best | What we take |
|---|---|---|
| Groww | Very few choices per screen, plain words, big price and one action | Plain-English verdict on top, one clear stance per company |
| Zerodha Kite | Minimal chrome, data-dense but quiet, no clutter | Quiet layout, numbers right-aligned, nothing decorative |
| Angel One ARQ Prime | Rule-based advice shown as a clear recommendation | A verdict band (Strong Accumulate to Avoid) driven by fixed rules |
| Tickertape | Scorecards and peer tables that can be scanned in seconds | Pillar bars on every card, side-by-side peer matrix |
| Simply Wall St | Visual storytelling of financial health | Score gauge, 5-year charts, value range drawn against the price |

What we deliberately avoid: hidden scoring (every point is shown with its input, formula and band), engagement tricks, and any number without a source and timestamp.

## Design system and client UX blueprint

- **Discovery home**: tabs for All, Large-cap, Mid-cap, Small-cap, Rising Stars and each sector. Each company is a card with a 0-100 gauge, verdict pill, price, 6-month move vs Nifty and five pillar bars.
- **One-page executive advisory** (opens from a card):
  1. Headline verdict and 100-point gauge, pillar bars, coverage (how many sub-metrics had data).
  2. Plain-English business summary from the data source, theme tailwinds (labelled as our framework), forensic flags.
  3. Five years of revenue, profit, margins, equity vs debt, cash from operations vs free cash flow.
  4. Price with 50 and 200-day averages, RSI and 1M/3M/6M returns.
  5. Peer matrix with the company's own row highlighted.
  6. Bear / base / bull value range drawn against the price, scenario table with every assumption, rule-generated catalysts and risks.
  7. Full scorecard: every sub-metric expands to show raw inputs, formula, bands and points; missing ones say "Data Unavailable".
  8. Verifier checks and data provenance with fetch time and source link.
- **Compliance footer** on every screen: research tool, not SEBI-registered advice.
- Visual language: white or deep-night ground, prussian blue for strength, carmine for weakness, amber for caution, Literata type, 44px touch targets, works at 360px width.

## Architecture

```
config/universe.json      stocks, sectors, tiers, themes, peer groups
equity_advisor/
  schema.py               CompanyData: one canonical model, money in Rs crore, provenance per field group
  data/base.py            DataAdapter interface (swap point for paid feeds)
  data/yahoo_adapter.py   default on your PC: yfinance, delayed/EOD, SQLite cache
  data/screener_capture.py verbatim Screener.in page captures (used to build the first snapshot)
  data/commodities.py     global futures momentum cards + Breeze MCX adapter skeleton
  data/cache.py           SQLite cache (12h prices, 7d statements)
  engine/indicators.py    CAGR, SMA, Wilder RSI, return windows
  engine/scoring.py       the 100-point rubric, BFSI override, missing-data normalisation, verdicts
  engine/valuation.py     two-stage FCF DCF (non-BFSI), justified P/B (BFSI), bear/base/bull
  engine/narrative.py     rule-generated headline, catalysts, risks, theme mapping
  agents/agents.py        Orchestrator (CIO) + Price, Financial/Forensic, Peer/Strategy, Valuation/Macro agents
  verifier.py             zero-hallucination checks on every brief
  snapshot.py             builds the timestamped snapshot.json
app/server.py             FastAPI: UI, /api/snapshot, /api/analyze/{symbol}, /api/commodities
app/static/index.html     the client UI (same file is published as the web page)
tests/                    rubric boundary tests, real-data end-to-end tests, adapter tests
```

The "agents" are deterministic Python components, not language models. The orchestrator runs them in parallel on the same verified data, then the verifier checks the result. Nothing in the pipeline writes a number that did not come from a data adapter.

## Scoring rules beyond the rubric text (documented assumptions)

- ROCE uses year-end capital employed: (PBT + interest) / (equity + borrowings).
- Margin expansion compares the latest year with the average of the three prior years.
- PE vs peers uses the source's own peer median when given, otherwise the median of configured peers.
- Margin spread uses latest-quarter net margin vs the median of listed peers, because it is the one margin every peer row carries.
- Innovation uses disclosed R&D % of sales when the source has it; otherwise a capex proxy (3-year growth of fixed assets + capital work in progress). Bands: >=15% 5, 10-14.9% 4, 5-9.9% 3, 0-4.9% 2, <0% 1.
- Governance is split into pledge (2 points, not in free feeds, so normally excluded) and promoter-holding stability over 4 quarters (2 points: >= -1 pp 2, -1 to -3 pp 1, below -3 pp 0). Widely held companies with no promoter group get "Data Unavailable".
- BFSI lower bands (the rubric fixes only the top band): ROE 12-14.9% 6, 10-11.9% 3; ROA 1.0-1.49% 5, 0.7-0.99% 2; asset quality by gross NPA: <=1.5% 7, <=2.5% 5, <=4% 2. Capital adequacy and 5-year P/B history are not in free feeds.
- Size bands are approximate: >= Rs 1,00,000 Cr large, Rs 30,000-1,00,000 Cr mid, below that small. "Rising Star" is a theme tag from the config.

## Free data reality check (December 2026)

- **Yahoo Finance via yfinance**: free, delayed/EOD, about 4 years of annual statements, works from a home PC. It was blocked from the cloud workspace that built this, so the first snapshot uses Screener.in public pages captured verbatim instead.
- **Screener.in**: 10+ years of consolidated statements and peer tables on public pages. Used here only as verbatim captures, not scraped by the app.
- **MCX**: there is no free official MCX API. Real MCX contract data needs a broker API (ICICIdirect Breeze, Choice FinX) or a vendor (TrueData). The commodities module scores global futures (gold, silver, crude, gas, copper) from Yahoo with an indicative INR conversion and ships a Breeze adapter skeleton.
- **Mutual funds** (not built yet): AMFI publishes free daily NAVs, which would make a clean next module.

## Update 28 Dec 2026: story cards and the conglomerate lens

- `engine/story.py` builds the "Why consider this equity" lines, the layman ratio cards and the Conglomerate / SOTP lens, only from pillar scores, sub-scores and sourced capture text.
- Conglomerates (`"conglomerate": true` in `config/universe.json`, now Reliance and L&T) have their P/E judged against their own 5-year median P/E, not a peer median, and the peer margin spread is left out as Data Unavailable. On Yahoo the 5-year median is approximate (fiscal-year-end close / that year's EPS).
- Segment revenue splits are premium-only on Screener, so the lens shows the sourced ownership stakes and shares and says what is missing.
- The UI is one page: hero verdict, lens, five-pillar radar, ratio cards with "?" tips, results charts, bear/base/bull bar, peer table, and a closed "Deep-Dive Audit & Formulas" section with every formula, raw table and verification check.
