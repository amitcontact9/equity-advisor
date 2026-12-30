# Personal Equity Advisor

A transparent 100-point scoring engine and advisory app for Indian stocks (NSE/BSE), built on free data.
Every sub-score shows its raw input, formula, band and points. Missing data is flagged, never invented.

> Research tool for personal use. Not investment advice and not from a SEBI-registered adviser.

## Run it on your Windows PC

1. Install Python 3.11 or newer from python.org (tick "Add Python to PATH").
2. Unzip this folder, then double-click **`Create desktop icon.bat`** once.
3. From then on, double-click the **Equity Advisor** icon on your desktop.

The icon opens the app in your browser with no black window. The very first time, a setup window installs the
libraries from `requirements.txt` (about a minute). Once a day the icon also refreshes every stock in the background;
reload the page a few minutes later to see the new data. To close the app, double-click `Stop Equity Advisor.bat`.

If you unzipped an earlier version before, the icon now stops that older copy and opens this one (it only stops
the Equity Advisor's own Python process on port 8000, never another program).

Other ways in: `start.bat` does the same in a visible window, and `py cli.py run` does it from a command prompt
(`py cli.py run --no-build` skips the refresh). If something goes wrong, `launch-log.txt` in this folder says why.
To run the tests: `py -m pytest -q tests`.

## Updates

Every time you open the desktop icon (or `start.bat`), the app checks this GitHub repository and, when there is a
newer `VERSION`, replaces its code files in a few seconds. Your own data is never touched: `output\`, `cache\`,
`raw_capture\`, `watch\`, `launch-log.txt` and your portfolio picks (kept in your browser) stay as they are.
With no internet it just opens the version you have.

The repository holds code only. The Screener and crypto captures and the snapshots are third-party data, so they come
with the app zip and are rebuilt on your PC; tests that read them are skipped when they are absent.

## What the app does

- **Story card for each stock:** 100-point score and one verdict pill (capped at Hold when the price is more than 15% above the model's middle-case value), "why consider" text, five-pillar radar, ratio cards in everyday words, results charts, bear/base/bull outlook, peers, and a closed Deep-Dive Audit with every formula.
- **Forensic banner:** pledge above 10%, negative operating cash flow two years running, debt up more than 40% in a year (not for banks), and 3-year cash/profit below 0.60x. A check with no data is skipped, never guessed.
- **Overrides shown on the card:** banks use ROE/ROA/asset quality; conglomerates (Reliance, L&T, ITC, M&M) are valued against their own 5-year median P/E; power utilities (Tata Power, NTPC) have debt judged on interest cover and steady operating cash instead of plain debt-to-equity.
- **Last updated** stamp in IST and a **Refresh Data** button that skips the cache, re-fetches Yahoo data for that stock and re-scores it.
- **Download 1-Page Memo (PDF):** prints an A4 memo (choose "Save as PDF").
- **PowerPoint** and **Slide show** buttons: a visual 7-slide deck; the .ppsx opens straight into slide show.
- **Nifty 200:** on your PC the app downloads the official Nifty 200 list from NSE Indices once a week (Nifty 100 members are Blue-chip, the rest Mid-cap) and scores all of them plus the hand-picked Rising Stars. It opens straight away on the data you have and shows "Scored X of 200" while it works, adding stocks as they finish. Yahoo requests are paced and cached, so later runs are quick.
- **What could happen next (each card):** careful, middle and hopeful paths at 3, 6, 12 and 24 months with the share's normal swings shaded, one plain sentence per case, an entry price zone (buy now or wait for ₹X to ₹Y), a stop-loss level, and "How many shares?" from your own limits (set under My Portfolio, saved only in your browser). On your PC it also shows analysts' targets from Yahoo, results and dividend dates, and Google News headlines, for comparison only; none of them change the score.
- **Learn tab:** five short lessons (shares, the five pillars, fair price, risk and stop-loss, building a portfolio), each with a live example and a 2-question quiz, then every term A to Z in everyday words with the chosen stock's own number, plus a plain-words deck and slide show.
- **Separate crypto page:** the 8 crypto majors scored by a fixed rubric on free public data (CoinPaprika, Binance, DeFiLlama, alternative.me), refreshed with the stocks; it falls back to the shipped captures when offline. Read-only: it never trades or connects a wallet. Crypto is unregulated in India, with 30% tax, 1% TDS and no loss set-off.
- **My Portfolio:** tick the stocks you hold, add ₹ amounts (or leave equal weight), and see the weighted score, sector bar, concentration warnings (one sector above 35%, top two above 60%) and holdings to look at. Your picks stay in your browser.

## Where the numbers come from

`py cli.py run` uses the **hybrid** source: for stocks with a Screener capture in `raw_capture\` the fundamentals come from that capture and only prices come from Yahoo, so a stock scores the same whichever feed it came from. Other stocks use Yahoo throughout, with operating profit and bank revenue mapped to Screener's definitions. `py cli.py compare HDFCBANK` shows the two sources side by side.

## Evening watch (cloud run or PC)

`py cli.py watch-urls` lists one Screener price address per captured stock (plus the Nifty 50). Save each address's JSON
text as `<SYMBOL>.json` in a folder (NIFTY.json for the index), then run
`py cli.py watch --prices-dir <folder>`. It rescores the captured stocks with those closing prices, saves
`watch/<date>.json`, compares with the previous day and prints only what changed: a verdict change, or a price that
moved into or below its buying zone. It prints `NO_CHANGES` when nothing did.

## Other commands

- `py cli.py build --source yahoo` or `--source capture` picks one source for everything.
- `py cli.py rescore TCS BEL HDFCBANK --out watch\today.json`, then `py cli.py diff watch\yesterday.json watch\today.json`, lists only stocks whose verdict or signal changed (the daily watch).
- `py cli.py check-symbols` lists any stock or peer symbol Yahoo no longer serves.
- `py cli.py ppt TCS` writes `output\decks\TCS.pptx` and `TCS.ppsx`.
- `py cli.py commodities` prints momentum cards for gold, silver, crude, natural gas and copper (global futures, not MCX prices).

## Add a stock

Add one line to `config/universe.json` with its NSE symbol, sector, tier, themes and 3-5 peer symbols, then run `py cli.py build`.

## Swap in a paid or broker feed later

Write a class that implements `DataAdapter` in `equity_advisor/data/base.py` (two methods: `get_company`, `get_benchmark`) and returns `CompanyData`. Nothing in the agents, scoring or UI changes. A skeleton for ICICIdirect Breeze (MCX) is in `equity_advisor/data/commodities.py`.

See `docs/DESIGN.md` for the UX benchmark, design blueprint, architecture and every documented assumption.
