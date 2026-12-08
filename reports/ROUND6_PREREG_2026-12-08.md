# Round 6 pre-registration: Gotobi USDJPY pre-fix drift (2026-12-08)

Written before any code for this rule exists and before any result. The code and this file are hashed into
`research_out/prereg/FREEZE_2026-12-08.json` before the single run. Nothing below changes after the run.

## Why this one rule
The Round 6 literature search (notes: `D:\HM_V5.0\research_out\round6\research_notes\Round 6 trading effects\`)
screened about 35 published effects on the active symbols against the exclusion inventory and XM costs
(`reports/ROUND6_RESEARCH_2026-12-08.md`). Gotobi is the only one with:
- a fixed, published rule;
- post-2015 evidence (2018-2020, net of spread);
- a family never tested in this repository;
- data already on hand (real XM M1 USDJPY# since 2015).

Every other candidate is dropped in the report with its reason.

## Rule (Bessho, Sugimoto & Suzuki 2023, arXiv 2301.13204, rule H1; one config, nothing selected)
- Gotobi day: a calendar date in Tokyo whose day-of-month is divisible by 5 (5, 10, 15, 20, 25, 30). If it falls
  on a Saturday or Sunday, the previous Friday is used instead.
- Trade only when the (shifted) gotobi day is Tuesday to Friday in Tokyo time (the paper excludes Mondays).
- On that day: buy USDJPY# at the open of the first M1 bar at or after 03:00 JST. Sell at the open of the first M1
  bar at or after 09:55 JST. Japan has no daylight saving, so this is 18:00 → 00:55 UTC of the day before.
- No stop and no filter. The paper's SMA golden-cross filter and its H2 short leg are not tested.

**Deviation, fixed now:** Japanese public holidays are not shifted, because no real holiday calendar is installed.
The paper moves a gotobi date that falls on a holiday to the previous business day. Here, such a date trades on
the holiday itself. This affects a few dates a year.

## Data, costs, booking
- `HM_MARKET_DATA=D:\HM_V5.0\market_traded`, USDJPY M1 (`*_M1_full`, real MT5, traded `#` symbol, from 2015-01).
- Costs: `tools.research.replay`. Each side pays half the bar's recorded spread plus 0.25 pip. Zero spreads are
  filled with the median (`fill_missing_spread`). Swap uses today's rate; USDJPY# is swap mode 0, so it is zero.
- Daily mark-to-market booking per unit notional (`replay.book`).

## Gate (PASS needs every line)
1. Out-of-paper sample: all days from 2015-01-01 to 2025-11-30, excluding 2018-01-01 to 2020-12-31. Daily net
   t ≥ 2.0 at 1x cost and t ≥ 2.0 at 1.5x cost.
2. Gross mean per trade ≥ 3 × the mean round-trip cost per trade over the same sample (the Round 6 screen).
3. At least 60% of calendar years net positive (2015-2017 and 2021-2025).
4. Post-publication net sum > 0 (2023-02-01 to 2025-11-30).
5. Holdout net sum > 0 (2025-12-01 to the end of the data; viewed before for other rules, so necessary, not
   sufficient).
6. Deflated Sharpe > 0.95 over the 1 trial of this round.
7. At least 30 trades in the out-of-paper sample.

Recorded, not gate lines:
- the paper's own window (2018-2020) on our data;
- the worst trade at 0.01 lot ($1,000 notional) against the 2.5% min-lot risk cap at $458 equity ($11.45).

## What a pass or fail means
- **Pass:** a paper-only rule `usdjpy_gotobi` in `jarvis/forward_tests/paper_lab.py`. Verdict on its forward
  journal only: ≥ 30 closed trades and t ≥ 2.0, read on 2027-03-08 and 2027-06-08. No real orders, and no
  settings change. Promotion is the operator's decision.
- **Fail:** dropped. No variants are run: no filter, no short leg, no other window, no other pair.

## Addendum 1 (2026-12-08, after the Gotobi run, before any live row): btc_us_hours_short

Operator decision 2026-12-08 ("Add it, paper only"). This is not a pass: the rule has no backtest, and the
only source is a broker note on 2022 (Bespoke, reported by Bloomberg) that found BTC weak during US cash hours. Its
prior is low (see `reports/ROUND6_RESEARCH_2026-12-08.md`, candidate 15).

- Rule: short BTCUSD# at the first fresh tick within 30 minutes after 09:30 New York, Monday to Friday. Cover at
  the first fresh tick at or after 16:00 New York the same day. No stop, no condition. It never crosses the
  17:00 New York rollover, so it pays no swap.
- Code: `jarvis/forward_tests/paper_lab.py` (`RULES`, the existing Round 4 machinery). There is no order code.
  Journal: `data/forward_tests/lab_btc_us_hours_short_shadow.jsonl`.
- Verdict: read on 2027-03-08 and 2027-06-08 (`python -m jarvis.forward_tests.paper_lab`). It passes only with
  ≥ 30 closed trades, mean net > 0 and t ≥ 2.0. A pass earns only a fresh pre-registered check and an operator
  decision. With t ≤ −2.0 after 30 trades, the rule is removed. Nothing switches to real orders by itself.
