# BTC/ETH direction: result (2026-12-13)

**The rule failed all five checks. It loses after costs in 2025-26, so it is shown as a trend, not a prediction, and is only journaled on paper.**
Rules: `CRYPTO_DIRECTION_PREREG_2026-12-13.md`. Tool: `tools/research/crypto_direction.py` (frozen, run once).

## Choosing on data before 2025 (net, main version with stop)
| Rule | Per day (bp) | t | Short trades (bp) |
|---|---|---|---|
| **Own H4 trend (chosen)** | **+14.8** | **2.40** | +0.6 |
| BTC's H4 trend for both | +11.8 | 1.79 | +1.0 |
| Own H1 trend | +9.7 | 1.56 | -3.6 |
| BTC's H1 trend for both | +8.0 | 1.25 | -2.3 |
| H4 trend + three same-way candles | +4.5 | 0.94 | -18.8 |
| H1 trend + three same-way candles | -23.0 | -7.79 | -19.7 |

## Test on January 2025 to 1 December 2026 (1,664 trades)
| Check | Result | |
|---|---|---|
| Net per day, t >= 2 | -13.1 bp, t -1.35 | fail |
| 2025 and 2026 both positive | -27.6 and +2.7 bp | fail |
| Better than always long | -13.1 against -11.1 bp | fail |
| Shorts not losing | -11.0 bp a trade | fail |
| Each coin positive | BTC -6.5, ETH -15.5 bp a trade | fail |

Before costs the average trade made +0.17 bp: the edge is gone, not just eaten by the spread. 42% of trades won.
Weekend trades: 446, -6.3 bp each. Held overnight: -15.0 bp a day, t -0.72, so there is no overnight version to offer.

## The engine's own crypto signals (before 2025, 12 H1 bars ahead, before costs)
- **Candle patterns:** BTC +4.8 bp, t 0.44 (4,350 readings); ETH -3.9 bp, t -0.69 (4,557). No value. The research bars
  carry no volume, so the patterns' volume bonus was not tested.
- **ETH/BTC ratio falling:** ETH then made +6.5 bp against +30.0 bp otherwise, t -1.92. Just short of the t 2 set beforehand.

## What changed in the engine
- Candle patterns no longer count toward crypto entries. They are still read and reported.
- The ETH-only BUY block is gone. It was one way BTC could show BUY while ETH showed nothing. It was a near miss,
  so removing it lets through some weaker ETH buys; every other check still applies, on demo and live.
- BTC and ETH on opposite sides in the same style: neither opens (`BTC/ETH Direction Agreement`).
- The chart of either coin shows both coins' H4 trend, worded as a trend and not a tested prediction.
- `crypto_trend_h4` runs in the paper lab, seven days a week: `python -m jarvis.forward_tests.paper_lab`.
