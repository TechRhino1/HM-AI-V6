# Round 9 results: BTC US-session intraday momentum, REJECT (2026-12-11)

Pre-registration: `reports/ROUND9_PREREG_2026-12-11.md`. Freeze: `research_out/prereg/FREEZE_2026-12-11_round9.json`.
Run once. Output: `research_out/round9/round9.json`, `trades_primary.csv`.

## Data
- XM `BTCUSD#` M5, real MT5 bars.
- The first New York day with all four bars is 2017-06-15; the last is 2026-11-30.
- 2,420 trades: 1,667 pre-ETF and 753 since 2024-01-11.

## Result (basis points of notional per trade)

| | n | Gross | t (gross) | Cost | Net | t (net) |
|---|---|---|---|---|---|---|
| Primary, pre-ETF | 1,667 | −0.06 | −0.04 | 589 | −589 | −41.2 |
| **Primary, since ETF** | **753** | **−0.68** | **−0.47** | **5.5** | **−6.2** | **−4.27** |
| Variant (prev close → 10:00), pre-ETF | 1,636 | +1.49 | +0.89 | 590 | −589 | −40.8 |
| Variant, since ETF | 753 | −0.10 | −0.07 | 5.5 | −5.6 | −3.89 |

Gates: all five fail. Deflated Sharpe 0.00. No counted year is net positive (2017–2026).

## Reading
- **No effect before costs.** The first half-hour's direction does not predict the last half-hour on BTC, before or after the ETFs; gross t is between −0.5 and +0.9. This is the same finding as on US indices (`LOWTF_RESEARCH_2026-12-02.md`).
- **Old costs.** XM's BTC spreads before 2022 were very wide (hundreds of bps), so pre-ETF net numbers mostly measure that cost. The gross column is the test.
- **Recent costs.** Since the ETFs, the 15:30 New York spread averages 5.5 bps, about twice the 24-hour median of ~2.5 bps. A same-day BTC trade needs more than 5.5 bps of gross edge to break even.

## Verdict
REJECT. Nothing is added to the engine or the paper lab.
