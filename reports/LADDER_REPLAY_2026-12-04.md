# Trade management fix and the M1-to-D1 ladder: what was measured (2026-12-04)

## 1. The gold trade

Ticket 2016572766, opened by the Gold Asia test module (`jarvis/forward_tests/gold_asia.py`), not the main engine.

| | Time (UTC) | Price |
|---|---|---|
| Open (buy 0.01) | 2026-12-03 23:02 | 3730.06 |
| High | 2026-12-04 01:05 | 3754.19 (about +$24 on a $15.40 risk, +1.6R) |
| Stopped | 2026-12-04 02:33 | 3715.77 (−$14.29) |

Root cause: `position_monitor.py` returned early for every position whose comment starts with `FT_`. All 38 real test-module trades so far had no profit lock, no take-profit and no high/low record. Fixed: the monitor now manages them like any other bot position.

## 2. Gold Asia rule with the lock and a target

Real XM M5 bars, 2011-12 to 2026-12, 3,205 nights, 0.423% stop, entry at the ask, 0.05 slippage per side. The lock is the engine's own rule (stop to +0.3R once +1R up, then 0.7R behind the high). Nothing was tuned.

| Version | Avg per night | t | Yearly | Winning years | Last 12 months |
|---|---|---|---|---|---|
| Stop only (before) | +1.80 bp | 2.38 | +4.64% | 9 of 13 | +21.1% |
| Stop + lock | +1.95 bp | 3.04 | +5.00% | 11 of 13 | +15.9% |
| Stop + lock + 2.5R target (now live) | +1.96 bp | 3.09 | +5.03% | 11 of 13 | +12.9% |

Paired, lock minus stop-only: +0.14 bp per night, t = 0.34. The lock does not add money on average. It helped on 295 nights and hurt on 242, was better in the first half of the sample and worse in the second. It makes results steadier and removes the "up +1R, closed at a loss" nights (123 of 3,205).

The lock is not measured on the other test modules (index dip-buy, USDJPY trend, trend router, Donchian). It is applied there because every trade is to be managed. Each module's paper copy keeps recording the original rule, so the difference will show.

## 3. M1-to-D1 ladder replay

17,605 setups the engine journalled from 2026-11-04 to 2026-12-01, replayed at market on real M1 bars with `tools/research/counterfactual.py` (net R after spread and slippage). The ladder was computed from closed M1, M5, M15, H1, H4 and D1 bars as of each setup's time.

| Ladder tier | Setups | Avg R | 95% range | Winners |
|---|---|---|---|---|
| against (refused) | 3,373 | −0.226 | −0.263 to −0.188 | 35% |
| small (0.5x) | 5,527 | −0.053 | −0.080 to −0.025 | 46% |
| medium (0.75x) | 3,510 | +0.014 | −0.022 to +0.049 | 47% |
| full | 5,195 | +0.202 | +0.167 to +0.237 | 51% |
| all setups | 17,605 | +0.003 | −0.014 to +0.020 | 46% |

Setups the engine was ready to trade (294): against −0.447R (41), small −0.081R (122), medium −0.098R (51), full +0.674R (80).

### Read this before trusting the table

- **Most of the effect is direction, not skill.** In these four weeks sells made +0.197R and buys lost −0.290R whatever the tier. Inside buys the tiers do not separate (against −0.320R, full −0.324R). Inside sells they separate a little (against +0.118R, full +0.248R). The ladder mostly leaned short in a month that fell.
- **One month, one market phase.** Trend filters of this kind lost over multi-year tests (`ROUND5_RESULTS`, `STYLE_REDESIGN_RESULTS`).
- **The ranges are too narrow.** Setups repeat hourly and across styles, so they are not independent.
- **It hurt on some symbols:** USDJPY (refused +0.323R, kept −0.388R) and US30 (refused +0.321R, kept −0.193R).

What the replay does support: over this sample the ladder did not refuse the winners. That is enough to run it on demo, not enough to call it an edge.

| Symbol | Refused n | Refused R | Kept n | Kept R |
|---|---|---|---|---|
| XAUUSD | 582 | −0.271 | 2,001 | +0.738 |
| BTCUSD | 322 | −0.430 | 1,299 | +0.149 |
| ETHUSD | 254 | −0.531 | 1,504 | +0.019 |
| SOLUSD | 409 | −0.103 | 2,125 | −0.135 |
| EURUSD | 419 | −0.196 | 1,631 | −0.008 |
| GBPUSD | 306 | −0.482 | 1,031 | +0.004 |
| NZDUSD | 302 | −0.159 | 1,167 | −0.265 |
| USDJPY | 196 | +0.323 | 760 | −0.388 |
| USDCHF | 112 | +0.036 | 443 | +0.130 |
| USDCAD | 58 | −0.769 | 518 | −0.115 |
| XAGUSD | 292 | −0.008 | 1,049 | +0.144 |
| UK100 | 62 | −0.553 | 308 | −0.244 |
| US30 | 47 | +0.321 | 329 | −0.193 |
| GER40 | 11 | −1.035 | 55 | +0.076 |

## 4. How the ladder runs

- `trading.mtf_ladder` = `auto` (code default): enforce on demo, journal-only on a live account. `off` switches it off; `shadow` records without acting.
- Enforce: a setup scoring −20 or lower in its own direction is refused (`MTF_LADDER_AGAINST`); below +30 it trades at 0.5x risk, below +60 at 0.75x, otherwise at the configured risk. It never raises risk.
- Every setup's six frame reads, score and tier are in the decision journal (`mtf_ladder`).
- Review after 30 closed demo trades per side: compare refused against taken in the journal before keeping it on.
