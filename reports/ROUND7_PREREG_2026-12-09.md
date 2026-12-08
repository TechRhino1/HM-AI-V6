# Round 7 pre-registration: pension month-end rebalancing (US500) and COT extremes (FX#, gold, silver) (2026-12-09)

Written before any code for these rules exists, before the COT and DGS10 data are downloaded, and before any
result. The code, this file and the data files are hashed into `research_out/prereg/FREEZE_2026-12-09.json`
before the single run. Nothing below changes after the run. Operator choice 2026-12-09: "Both, one round". Each
rule must pass on its own. No variants are run afterwards.

## Rule A: pension rebalancing pressure on US500 (Harvey, Mazzoleni & Melone 2025)
Source: Harvey, Mazzoleni & Melone, "The Unintended Consequences of Rebalancing" (NBER, 2025). Their slides give the
signal: a 60/40 fund resets to 60% equity on the last business day of each month and drifts with returns in
between. Over 1997–2025 the coefficient on calendar × week 4 is −0.28. K. Daniel's discussion uses rebalancing 5
trading days before month end. That definition is adopted here, with one config and nothing selected.

- Trading days: the US500 D1 bars on the broker clock (`tools.research.data.bars("US500", "D1")`), grouped by
  broker calendar month.
- Weight: w = 0.60 at the close of the last trading day of the prior month. Each day after that,
  w_t = w·(1+R_eq) / (w·(1+R_eq) + (1−w)·(1+R_bd)), where:
  - R_eq is the US500 close-to-close return;
  - R_bd = y_{t−1}/252 − 8.5·(y_t − y_{t−1}), with y the FRED DGS10 10-year yield as a decimal, taken on the
    latest FRED date at or before the broker date and forward-filled over FRED gaps. The duration of 8.5 is fixed.
- Signal: w at the close of the 6th-to-last trading day of the month.
- Trade: side = −sign(w − 0.60). Equities ahead means the funds sell, so go short. Enter at the open of the
  5th-to-last trading day (the close of the day before). Exit at the open of the first trading day of the next
  month. One trade a month, no stop, no threshold.

## Rule B: COT positioning extremes, contrarian (FX#, gold, silver)
No accessible published fixed rule was found. The COT Index form (Briese) is the practitioner standard. RBNZ
(2018) found weak predictive power for FX positioning. **The prior is low.** One config, nothing selected.

- Data: the CFTC legacy futures-only reports (`deacot{YEAR}.zip`, 2008–2026), matched by the CFTC contract
  market code (stable across the renames):
  - 099741 EUR → EURUSD#
  - 096742 GBP → GBPUSD#
  - 097741 JPY → USDJPY#, side inverted
  - 232741 AUD → AUDUSD#
  - 112741 NZD → NZDUSD#
  - 088691 gold → XAUUSD
  - 084691 silver → XAGUSD
- Net = non-commercial long − non-commercial short. COT Index = 100·(net − min)/(max − min) over the trailing 156
  weekly reports, the current one included. A full window is required, and a week with max = min is skipped.
- Position on the futures asset: −1 if the index ≥ 80, +1 if ≤ 20, otherwise flat. For USDJPY# the trade side
  is the negative of that.
- Timing: the report as of Tuesday T is public on Friday afternoon (New York). Enter at the open of the first D1
  bar dated on or after T + 6 days (the Monday). Exit at the open of the first D1 bar on or after the next
  report's T + 6 days. Each week is its own trade, and back-to-back extreme weeks each pay their costs. No stop.
- Booking: each symbol is booked per unit notional. The rule's daily return is the mean across the 7 symbols
  (flat = 0). The gate is read on that pooled series. Per-symbol results are recorded, not gated.

## Data, costs, booking (both rules)
- `HM_MARKET_DATA=D:\HM_V5.0\market_traded`, real XM MT5 bars. D1 is built from M5 on the broker clock, from
  2011-12.
- Weekend-dated D1 bars (Saturday or Sunday on the broker clock) are dropped before anything else. They are stubs
  in the pre-2016 coarse MT5 back-fill (about 50 a year on US500 in 2011–2014, and 19 on EURUSD). US500 bars
  before 2016-10 are daily back-fill, which is still valid for a D1 rule. This was added before the freeze, after a
  trade-date check only, with no returns computed.
- Costs: `tools.research.replay`. Each side pays half the bar's recorded spread plus 0.25 pip. Swap uses today's
  broker rate: US500Cash# is swap mode 3 and pays it; the FX#, gold and silver symbols are mode 0, so zero.
- Daily mark-to-market booking (`replay.book`).
- External data: CFTC `deacot2008.zip`–`deacot2026.zip` and FRED `DGS10` CSV. Each is downloaded once to
  `D:\HM_V5.0\market_traded\external\round7\` and hashed in the freeze. Nothing is generated.

## Gate (per rule; PASS needs every line)
1. Test sample: 2012-01-01 to 2025-11-30. Daily net t ≥ 2.0 at 1x cost and t ≥ 2.0 at 1.5x cost.
2. Gross mean per trade ≥ 3 × the mean cost per trade (spread, slippage and swap) over the test sample.
3. At least 60% of calendar years net positive (2012–2025).
4. Recency net sum > 0:
   - Rule A: post-publication, 2025-03-01 to 2025-11-30.
   - Rule B: 2021-01-01 to 2025-11-30.
5. Holdout net sum > 0 (2025-12-01 to the end of the data). This window was viewed before for other rules, so the
   line is necessary, not sufficient.
6. Deflated Sharpe > 0.95, with 2 trials (both rules of this round).
7. At least 30 trades in the test sample.

Recorded, not gated: per-year results, Rule B per symbol, and the worst single trade.

Known limitation: Rule A's test sample lies inside the paper's own 1997–2025 sample. Only line 4 and line 5 are
outside it.

## What a pass or fail means
- **Pass:** a paper-only rule in `jarvis/forward_tests/paper_lab.py`. Verdict on its forward journal only:
  ≥ 30 closed trades and t ≥ 2.0, read on 2027-06-09 and 2027-12-09. Rule A makes about 12 trades a year, so its
  first read may come early with too few trades, and it will be read again. No real orders and no settings
  change. Promotion is the operator's decision.
- **Fail:** dropped. Not tried afterwards:
  - other days before month end, thresholds on |w − 0.6|, or other durations;
  - other COT lookbacks or cutoffs, trend-following COT, or the disaggregated or TFF reports;
  - other symbols.
