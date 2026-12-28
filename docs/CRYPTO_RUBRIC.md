# Crypto 100-point rubric (v1, 28 Dec 2026)

Same rules as the equity rubric: every sub-score shows its raw input, formula, band table and points.
A sub-metric with no data is "Data Unavailable" and is left out of its pillar's denominator; one that does
not fit the coin's role is "Not applicable" and is treated the same way. Pillar = earned / available x pillar max.

| Pillar | Max | Sub-metrics (points) |
|---|---|---|
| Size & Liquidity | 20 | Market cap (10): >=$100bn 10, $20-100bn 8, $5-20bn 6, $1-5bn 4, $0.2-1bn 2 · 24h volume (5): >=$1bn 5, $250mn-1bn 4, $50-250mn 3, $10-50mn 1 · Turnover = volume / market cap (5): 2-25% 5, 1-2% or 25-50% 3, 0.5-1% 1, else 0 |
| Risk: Volatility & Drawdown | 25 | Annualised volatility, weekly log returns x sqrt(52) (10): <45% 10, 45-60 8, 60-75 6, 75-90 4, 90-110 2 · Worst 52-week fall on weekly closes (10): better than -30% 10, -45 8, -60 6, -75 4, -85 2 · Distance from all-time high (5): within -20% 5, -40 4, -60 3, -75 2, -90 1 |
| Momentum & Trend | 20 | 13-week return (5) · 52-week return (5) · 26-week strength vs Bitcoin (5; not applicable to BTC) · Price vs 30-week average (5): above 5, 0 to -10% 3, -10 to -25% 1 |
| Supply & Tokenomics | 15 | Hard cap (5): fixed max supply 5, none 1 · Float = circulating / total supply (10): >=95% 10, 85-95 8, 70-85 5, 50-70 2 |
| Adoption & Track Record | 20 | Years of trading history (5): >=10y 5, 7 4, 5 3, 3 2, 1 1 · Market-cap rank (5): top 5 5, 6-10 4, 11-20 3, 21-50 2, 51-100 1 · DeFi TVL on own chain (10, smart-contract platforms only): >=$10bn 10, $2-10bn 8, $0.5-2bn 6, $0.1-0.5bn 4, $20-100mn 2, >0 1 |

Verdicts (same as equity): 80+ Strong Accumulate, 65+ Accumulate, 50+ Hold, 35+ Watchlist, below 35 Avoid.

## Documented assumptions (this app's, not the user's rubric)

- **Trend guard** (`TREND_GUARD` in scoring.py, on by default): if price is more than 20% below its 30-week
  average, an Accumulate or Strong Accumulate verdict is capped at Hold and the card says why. Structural
  strength (size, supply, adoption) should not override a falling trend in an asset this volatile.
- **Bands are relative to crypto.** Bitcoin's ~50% volatility earns 8/10 here; the same number would be
  very high for an Indian large-cap stock (Nifty 50 usually runs 12-20%).
- **Role lens.** TVL only measures smart-contract use, so it applies to platforms (ETH, SOL, BNB, ADA) and
  is "Not applicable" for Bitcoin (store of value), XRP (payments), Dogecoin (meme) and Chainlink (a token
  that runs on other chains). Their Adoption pillar is scored on history and rank.
- **Float** uses circulating (market cap / price) over total supply, not max supply, because coins already
  minted but held in escrow, treasury or unlock schedules are the real overhang. BNB's 200m max is a
  historical ceiling that burns keep it below.
- **Not in free feeds, so not scored:** net annual issuance, developer activity, holder concentration,
  exchange reserves, staking yield. Fear & Greed is shown as market mood but not scored.
- Weekly closes come from Binance USDT pairs; the last candle is the week still open, so it equals the
  current price. All drawdowns use closes, not intraweek lows.
