# Fresh-universe test: pre-registration (written 2026-12-01, before any data on these symbols is fetched)

## Why
The strategy lab (`STRATEGY_LAB_RESULTS_2026-12-01.md`) has now shown every year of the 16 traded symbols,
holdout included, so any rule picked from it cannot be judged on them again. The account is fixed (XM Ultra
Low Standard, demo). The account also lists symbols the research has never touched, so a rule fixed now
and tested **unchanged** on those symbols is a genuine out-of-sample test.

## Two rules, fixed from the lab's strongest leads (no parameters chosen on the fresh symbols)
- **R-IDX, equity-index dip buying:** D1 bars (broker day), Bollinger(50, 2.5) long only: buy when the
  close is more than 2.5 standard deviations below its 50-day mean, exit when the close is back at the mean.
  Lab lead: the walk-forward choice for GER40 and UK100 in the latest blocks, holdout positive on both.
  Economic basis: short-term reversal in equity indices plus the equity premium.
- **R-TREND, intraday trend following:** H1 bars, Donchian 20 both sides: enter on a close beyond the prior
  20-bar high/low, exit on a close beyond the prior 10-bar opposite extreme. Lab lead: gold, OOS t +5.4.
  Economic basis: time-series momentum in commodities and crypto.

Code: `tools/strategy_lab.py` `boll(b, 50, 2.5)` long-only and `donchian(b, 20)`, its cost model unchanged
(real per-bar spread with zero-spread history filled, 0.5 pip slippage, today's swap, triple day).

## Fresh symbols (exact XM Ultra Low names; none was used in any earlier study)
- R-IDX: US500Cash#, US2000Cash#, US400Cash#, USFANGCash#, JP225Cash#, FRA40Cash#, EU50Cash#, AUS200Cash#,
  HK50Cash#, IT40Cash#, NETH25Cash#, SWI20Cash#, SpainCash#, CA60Cash#, ChinaHCash#, CHN50Cash#, SA40Cash#,
  Sing30Cash#, TaiwanCash#, GerMid50Cash#, GerTech30Cash#.
- R-TREND: OILCash#, BRENTCash#, NGASCash#, XPTUSD.i#, XPDUSD.i#, LTCUSD#, XRPUSD#, BCHUSD#, ETCUSD#,
  ADAUSD#, DOTUSD#, LINKUSD#, DOGEUSD#, XLMUSD#, EOSUSD#, DASHUSD#.
Deepest real M5 history MT5 returns, provenance-checked; a symbol with under 3 years of bars is dropped.

## Acceptance, per rule (book = equal weight of its fresh symbols, each scaled ex ante to 10% annual
volatility on its own trailing 126-day returns)
1. Book daily net mean > 0 with t ≥ 2.0 over all available history.
2. At least 60% of the fresh symbols net positive (unscaled).
3. Book net positive in at least 60% of calendar years.
4. Book net positive over the last 12 months (2025-12-01 → 2026-11-30).
A rule that passes is deployed to the demo account as a forward test on every symbol of its class (fresh and
original), each symbol traded with its own data, stop and size. A rule that fails is dropped. No variants.
