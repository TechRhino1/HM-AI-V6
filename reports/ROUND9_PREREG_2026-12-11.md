# Round 9 pre-registration: BTC US-session intraday momentum (2026-12-11)

Written before any return was computed. Code: `tools/research/round9.py`. Freeze: `research_out/prereg/FREEZE_2026-12-11_round9.json`.
Run once against the freeze; the results go to `reports/ROUND9_RESULTS_2026-12-11.md`.

## Source
- Intraday momentum: the first half-hour of the US session predicts the last half-hour.
  - Gao, Han, Li & Zhou (JFE 2018) found it in US equities.
  - Shen, Urquhart & Wang (Financial Review 2022) found it in Bitcoin.
- It is candidate 2 in `reports/BTC ETH trading bot research.md`.
- This project already rejected the effect on US indices (`LOWTF_RESEARCH_2026-12-02.md`) but never tested it on BTC.

## Data
- XM `BTCUSD#` M5 bars, provenance MT5_TERMINAL_REAL, 2013-01 → 2026-12-01 (`<HM_MARKET_DATA>/research/BTCUSD/BTCUSD_M5_5475d.parquet`, via `tools/research/data.bars`).
- Bars are bid prices with a per-bar spread (zero spreads filled with the symbol's median relative spread).
- Times are converted to America/New_York (broker clock − 7 h, DST-exact). A bar is labelled by its open time.

## Rule (primary)
- **Day:** a New York weekday (Mon–Fri) with bars at 09:30, 09:55, 15:30 and 15:55. US holidays are not removed.
- **Signal:** `r1 = close(09:55 bar) / open(09:30 bar) − 1`, the first half-hour return to 10:00.
- **Trade:**
  - Side is `sign(r1)`; flat when `r1 = 0`.
  - Enter at the open of the 15:30 bar and exit at the close of the 15:55 bar (16:00).
  - Never held through the 17:00 rollover, so no swap.
- **Cost:** one full spread per round trip, `spread(15:30 bar) × point / entry price`. The stress case uses 1.5× that.
- **Units:** net return per trade in basis points of notional. The daily series is one trade per day.

## Variant (reported; counted as a trial for the deflated Sharpe, trials = 2)
- `r1' = close(09:55 bar) / close(previous weekday's 15:55 bar) − 1`. This is the overnight-plus-first-half-hour return (Gao et al.'s original); trade, cost and gate are the same.

## Windows
- **Pre-ETF:** days before 2024-01-11, the US spot ETF launch.
- **Confirmation:** 2024-01-11 onward.

## Gate (primary; ACCEPT only if all hold)
1. Confirmation mean net > 0 at 1× cost and at 1.5× cost, with t ≥ 2.0 at 1× cost.
2. Pre-ETF mean gross > 0, so the effect has the same sign before and after the ETFs.
3. Confirmation mean gross ≥ 2 × confirmation mean cost.
4. ≥ 60% of calendar years with ≥ 100 trades are net positive at 1× cost.
5. Deflated Sharpe ≥ 0.95 on the confirmation daily series, trials = 2 (primary and variant).

The variant is reported with the same numbers but cannot be accepted on its own.

## If accepted
- It becomes a paper-only forward-test candidate.
- Nothing trades on the demo or live account without the operator's approval.
- A real demo order needs a fresh pre-registered verdict rule (≥ 60 trades).

## If rejected
- The results report says so and nothing changes.
