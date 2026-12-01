# M1/M5 research: faster exits, entry timing, market alerts, new M5 strategies (2026-12-02)

**Bottom line: 1 of 149 pre-registered tests passed, and it is worth about +0.1%/yr.** Faster analysis on M1/M5 does not add meaningful profit to the three live strategies at XM costs. Four results matter more than the one pass:
1. **IBS fills: "wait for a pullback, else enter anyway" was the strongest overlay out of sample on all four indices, but it lost to the baseline in the blind holdout on every one.** Not shipped. It is the best candidate for a shadow forward test.
2. **UK100 and GER40 IBS are much weaker than the deployment report says:** OOS t 0.95 and 1.37 here, vs 2.16 and 2.02 in `MULTI_STYLE_EDGE_RESULTS_2026-12-01.md`. That report re-entered the day after a stop-out, which the live code does not do. Its fills also ignored the wide first-bar spread (UK100: median 450 points at 01:00 vs 200 normally).
3. **Gold Asia: break-even at +0.5R raises OOS Sharpe from 0.59 to 0.88, but the paired gain is not significant** (t 1.72) and the holdout is slightly worse. Not shipped.
4. **None of the new M5 strategies survives costs:** 22 tests (ORB, intraday momentum and first-hour continuation, on 8 symbols). This confirms `SCALP_M5_RESULTS_2026-12-01.md`, and SCALP stays disabled.

## Method
- **Script:** `scratch/exp10_lowtf_overlays.py`; full output in `scratch/exp10_out/*.log`.
- **Data:** real XM M5, 2011-12 → 2026-12-01; real XM D1; real USD high-impact release times from `data/news_history_usd.json` (2018+).
- **Replay:** each live strategy is replayed trade by trade on M5. A baseline replays the deployed rules on the same bars:
  - Gold Asia: 01:00–10:00 broker, 0.423% stop.
  - USDJPY: H1 SuperTrend(10,3) long-only, with the band ratchet stop.
  - IBS: `index_ibs.py` logic and stops, including re-entry only on a fresh IBS < 0.25 close after a stop.
- **Costs:** half the recorded spread + 0.5 pip slippage per side, exact XM swaps.
- **Returns:** per 1x notional, booked on the exit day.
- **Gate (pre-registered in the script header before the first run):** variant OOS t ≥ 2 at 1x, OOS > 0 at 1.5x, holdout > 0, **paired daily difference vs baseline OOS t ≥ 2, and holdout difference ≥ 0**.
- **IBS rerun:** the IBS re-entry fix and the two fill-timing variants were added as a dated addendum, before those runs.
- **Clock bug caught by a sanity check:** the first IBS run labelled D1 bars by UTC date, one day early, so D1 highs matched the M5 day highs on only 1.2% of days. Fixed: 100% match on all four indices before any IBS result was used.

Baselines here differ from the earlier reports because this replay walks real M5 paths with the live stop and fill rules. Every variant is compared against the same-engine baseline, so the comparisons are like for like.

## Baselines (live rules on M5)
| Strategy | Trades | OOS ann | Sharpe | t | Yrs + | Holdout | 1.5x t |
|---|---|---|---|---|---|---|---|
| Gold Asia (0.423% stop) | 3514 | +3.42% | 0.59 | 2.24 | 10/15 | +21.25% | 1.41 |
| USDJPY H1 SuperTrend | 1124 | +2.86% | 0.56 | 2.11 | 9/15 | +0.62% | 1.64 |
| IBS US500 (1.5% stop) | 671 | +6.42% | 0.68 | 2.57 | 13/15 | +12.23% | 2.43 |
| IBS NAS100 (2.5%) | 664 | +11.18% | 0.92 | 3.47 | 12/15 | +18.27% | 3.33 |
| IBS UK100 (2.0%) | 647 | +2.39% | 0.25 | **0.95** | 9/15 | +13.09% | 0.48 |
| IBS GER40 (2.5%) | 643 | +4.55% | 0.36 | **1.37** | 10/15 | +14.59% | 1.25 |

## 1. Faster exits (M5 break-even, M5 ATR trail, gold time stop, intraday IBS exit)
| Strategy | Best exit overlay | OOS ann (vs base) | Paired t | Holdout diff | Result |
|---|---|---|---|---|---|
| USDJPY | break-even at +1R | +2.96% (+2.86%) | **+4.02** | 0.00 | **PASS** (+0.10%/yr; on the M1 year it changed 0 trades) |
| Gold Asia | break-even at +0.5R | +4.57% (+3.42%) | +1.72 | −1.58 | fail |
| Gold Asia | time stop 05:00 | +3.75% | +0.63 | +3.61 | fail |
| IBS (all 4) | break-even, trail, intraday exit | lower than base on most | ≤ +0.35 | mixed | fail |

M5 ATR trails hurt every strategy: an M5 ATR is far too tight for H1/D1 trades.

## 2. Entry timing (limit at entry − k·ATR(M5) for N bars; "skip" = drop the trade if not filled, "chase" = market entry after N bars)
- **"Skip" loses on every strategy.** The trades that never pull back are the winners.
- **"Chase" on IBS** (example: k 0.5, N 6):

| Symbol | OOS ann (base) | Paired t | Holdout diff |
|---|---|---|---|
| US500 | +9.74% (+6.42%) | +2.72 | −2.55 |
| NAS100 | +14.05% (+11.18%) | +2.20 | −4.83 |
| UK100 | +7.34% (+2.39%) | +4.08 | −0.71 |
| GER40 | +10.51% (+4.55%) | +4.60 | −0.70 |

  It failed the holdout criterion on all four, at every k and N, so it is not shipped. Caveats:
  - Fills here are on touch, which is optimistic for a limit order.
  - The gain is consistent with simply avoiding the 01:00 first-bar fill.
  - The direct test of that idea ("fill_session", "fill_spread_ok") did **not** pass either: fill_session lost badly in the holdout.
- **Gold and USDJPY:** limits do not help (gold is much worse; USDJPY is flat).

## 3. Faster market alerts (entry vetoes)
| Veto | Effect |
|---|---|
| Spread > 2× its 20-day median | Removes trades but adds nothing (paired t ≤ +1.27). On UK100 it removes the whole holdout. |
| Shock bar (range > 3 × ATR) | Paired t between −1.7 and +1.0; no strategy improves. |
| USD high-impact release ±15 min | **Never triggered:** in the replay (2018+), no entry fell within 15 minutes of a release. Gold and IBS enter at 01:00 broker, far from US release times, and no USDJPY entry happened to coincide. |

## 4. New M5 strategies (gate: t ≥ 2 at 1x and 1.5x, holdout > 0, ≥ 60% positive years)
| Strategy | Symbols | Best OOS t | Result |
|---|---|---|---|
| 30-min opening-range breakout (plain and ≥ 10× cost filter) | US500, NAS100, US30, GER40, UK100, XAUUSD, EURUSD, GBPUSD | +0.82 (XAUUSD) | all fail |
| Intraday momentum (first half hour → last half hour) | US500, NAS100, US30 | −2.15 | all fail (negative) |
| First-hour continuation | US500, NAS100, US30 | +1.28 (NAS100) | all fail |

## What ships
- **USDJPY:** a break-even stop once the trade reaches +1R, in `jarvis/forward_tests/usdjpy_carry.py`. It passed the pre-registered gate, but it is worth about +0.1%/yr; it is a small risk cap, not a profit source.
- **Nothing else changes in live code.** SCALP stays disabled.

## Virtual shadow journals (exp11, 2026-12-02)
`scratch/exp11_virtual_shadow.py` replays every enabled forward test's live rules on MT5 history and writes per-trade journals to `scratch/exp11_out/*.csv` (summary in `summary.csv`).

**Read this first:** gold, USDJPY and IBS were chosen on this same history, so their rows restate the backtest; they are not a forward result.

| Strategy | Trades | Win % | OOS t | Last 12 months |
|---|---|---|---|---|
| Gold Asia | 3514 | 48.8 | 2.24 | +21.25% (256 trades) |
| USDJPY (with break-even at +1R) | 1124 | 38.9 | 2.19 | +0.62% (71 trades) |
| IBS US500 / NAS100 | 671 / 664 | 62 / 67 | 2.57 / 3.47 | +12.2% / +18.3% |
| IBS UK100 / GER40 (shadow only) | 647 / 643 | 62 / 63 | 0.95 / 1.37 | +13.1% / +14.6% |
| Index dip-buy, equal-weight book of 21 indices (shadow only) | 390 | — | ~~3.74~~ **≈1** (see below) | +6.40% |

Index dip-buy details:
- 17 of 21 indices were positive out of sample, and 18 of 21 in the last 12 months.
- **Worst trades: −26% (Spain), −23% (Italy) and −23% (France), all in the March 2020 crash.** The shadow rule has no stop.
- The 3×ATR stop on the real layer was not replayed.

### Reconciled: the dip-buy t of 3.74 is an artifact; the report's 0.95 stands
`scratch/exp12_dipbuy_reconcile.py` runs the report's own code (`tools/fresh_universe_test.py`, on its data in `HM_scalp_impl`) and changes one thing at a time:

| Step | Book t |
|---|---|
| Report method (vol-scaled, 19 fresh indices, full period, daily mark-to-market) | **+0.95** (reproduced exactly) |
| … out of sample only | +0.49 |
| … unweighted | +1.24 |
| … plus the 4 origin indices | +1.33 |
| … P&L booked as one lump on the exit day (the exp11 method) | **+5.13** |

**Cause:** booking each trade's P&L on its exit day hides the swings while the trade is open.
- The mean return is identical either way (0.92 bp/day).
- But the daily standard deviation falls from 37.7 bp to 10.2 bp, because a dip-buy trade is held for weeks.
- For example, the book's −9.7% in March 2020 never appears; only the final result of each trade does.

So the t-stat is inflated about 4×. Dip-buy stays a small, unproven effect (t ≈ 0.5–1.3), and it stays shadow-only.

**Effect on the other numbers in this report:**
- Gold Asia (closed the same day) is unaffected.
- IBS (held 2–4 days) and USDJPY (held hours to days) are slightly flattered in absolute t.
- The overlay comparisons are paired on the same booking, so their pass/fail results stand.
- Use daily mark-to-market for any absolute t on multi-day holds.

## Recommended next steps (not done)
1. **Do not auto-promote UK100/GER40 IBS to real trading** as equity grows. Under live-faithful replay they are t 0.95 and 1.37, below the bar they were deployed on.
2. **IBS "limit then chase" fill:** run it as a shadow-only forward test alongside the live fill (log both prices per signal). Decide after ≥ 60 signals.
3. The edge in this system comes from the D1/H1 signals. Faster timeframes add cost and noise, not profit, at XM's spreads.
