# Research round 3: pre-registration (2026-12-03)

Written **before any code for these candidates exists and before any result**. Frozen in
`research_out/prereg/FREEZE_2026-12-03c.json` (this file, the study code and the data files, hashed) before the
first run. Nothing below may change after the first run; a change needs a dated addendum and both results reported.

Operator request (2026-12-03): "add more strategies and dynamic auto-select by market condition; research and
improve". Dynamic selection and 120+ configurations were already tested and failed (STRATEGY_LAB, STYLE_REDESIGN,
the Phase D allocator). This round tests only ideas **no earlier report covers**, each as ONE fixed rule taken from
the literature. No grid, no selection, no "current condition" switch.

## What was checked as already tested (not repeated)
Opening-range breaks, gap fades, sweep reversals, session legs, Asia-range breakouts, H1/D1 pairs, volatility
breakouts, trend books, TSMOM, index and FX cross-sectional momentum, turn-of-month, pre-holiday, Halloween, ECB-fix
and 4pm-fix reversals, crypto session reversal, carry-trend, index dip-buying, Donchian/MA/RSI(2)/Bollinger labs,
USD release reactions, regime gates, vol scaling, meta-labeling.

## Data, costs, periods
- Root `D:\HM_V5.0\market_traded` (real MT5 bars, provenance MT5_TERMINAL_REAL; FX on the traded `#` symbols).
- Costs as STYLE_REDESIGN_PREREG: half the bar's recorded spread + 0.5 pip slippage per side, zero spreads filled
  at the median; today's XM swap per rollover, tripled on the triple day (`tools.research.replay`).
- Returns per unit notional, daily mark-to-market (`replay.book`).
- OOS: each rule's first eligible day → 2025-11-30. Holdout: 2025-12-01 → 2026-12-01 (not blind: necessary, not
  sufficient).
- FOMC times: `data/news_history_usd.json` (Fed calendars, 2018+).

## Candidates (3 configs; DSR counts all 3)

### T1 pre-FOMC drift (Lucca & Moench, J. Finance 2015)
US500, long only. For each **scheduled** FOMC statement in the news file (the unscheduled 2020-03-03 and 2020-03-15
are excluded): enter at the open of the first M5 bar at or after (statement time − 24 h), exit at the open of the
first M5 bar at or after (statement time − 15 min). No stop (the paper has none). One rollover is held and paid.

### T2 IBS on indices it was never tried on
The live `INDEX_IBS_D1` rule unchanged (`baselines.run_ibs`: enter at the next day's first bar after a D1 close with
IBS < 0.25; exit after a close above the prior high or IBS > 0.75), with one fixed 2.0% stop (the middle of the live
stops), on the 13 fresh indices: AUS200CASH, CHN50CASH, EU50CASH, FRA40CASH, HK50CASH, IT40CASH, JP225CASH,
NETH25CASH, SPAINCASH, SWI20CASH, US2000CASH, CHINAHCASH, SING30CASH. Each symbol starts at its `true_res_from` month
in `reports/DATA_VALIDATION_2026-12-02.md` (real M5 only; back-filled daily bars are not traded). Book = equal-weight
mean over the 13 symbols (a symbol not yet started counts as 0).

### T3 month-end FX rebalancing (Melvin & Prins, J. Financial Markets 2015)
EURUSD and GBPUSD. On the last broker trading day of each calendar month: signal = sign of the US500 return from the
previous month's last D1 close to the close of the second-to-last trading day of this month (known before entry).
Signal > 0 (US equities up, foreign holders sell USD to re-hedge): long both pairs; signal < 0: short both. Enter at
the open of the first M5 bar at or after 12:00 London time, exit at the open of the first M5 bar at or after 16:00
London time (the WM fix). No stop, no rollover held. Book = mean of the two pairs.

## The gate (a candidate passes only if every line holds)
1. OOS t ≥ 2.0 at 1x cost **and** at 1.5x cost (daily mark-to-market book).
2. Deflated Sharpe > 0.95 against the 3 configs of this round (`tools.research.stats.deflated_sharpe`).
3. ≥ 60% of OOS calendar years positive, and holdout sum > 0.
4. Holds a rollover (T1, T2): OOS mean > 0 with swap ×2.
5. T2 only (not symbol-specific): at least 8 of the 13 symbols have a positive OOS sum.
There is no walk-forward line: each candidate is one config and nothing is selected.

Recorded, not a pass/fail line: the minimum-lot loss at the rule's stop (T2) or at its worst OOS trade (T1, T3)
against $449 equity and the 3.5% cap, and the equity at which it fits.

## What a pass means
A passing rule becomes a **shadow-only** forward-test module proposal for the operator. Nothing goes to real orders
from this study, and `config/settings.json` is not touched.

## Stated limits
- T1 has about 63 OOS trades (8 a year from 2018): low power. A fail means "not shown", not "disproved".
- T2 is the same rule family as a live module: a pass adds symbols, not an independent edge.
- Three candidates is a small round by design; multiple testing across the whole project is far larger than 3, so
  the DSR line understates it. The holdout has been viewed many times this week.
