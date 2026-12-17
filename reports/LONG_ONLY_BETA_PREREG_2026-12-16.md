# Pre-registration: long-only beta book (2026-12-16)

**Written before any return, cost or drawdown figure in this study was computed.**
This is a genuinely different book from the signal strategies: it does not try to time
entries. It tests whether simply *owning* drift-positive assets, net of real XM costs and
minimum-lot constraints, can do what the intraday signals cannot.

## 1. Hypothesis H

A long-only, volatility-weighted, monthly-rebalanced basket of drift-positive assets earns a
positive net return after real spreads and swap at a viable account size — and no asset in it
requires a signal to have positive expectancy. This is beta, not alpha: if it works, it works
because gold/equity indices rise over decades, not because the bot predicts direction.

## 2. Universe (fixed before the run)

Instruments with ≥ 5 years of real MT5 D1 bars in `D:\HM_V5.0\HM_scalp_impl\data\market`
and a plausible long-run upward drift: **XAUUSD, XAGUSD, US500, NAS100, US30, UK100, GER40**.
BTCUSD/ETHUSD are excluded from the primary test: their long D1 files are absent at this
root; they will be reported descriptively only if 365d data is available.

## 3. Two variants only (correct for both trials)

- **V1 — buy-and-hold:** long every instrument always; weights ∝ 1/σ (inverse daily volatility),
  renormalised monthly.
- **V2 — trend filter:** long an instrument only while `close > SMA200` (daily); otherwise flat;
  same weights and monthly rebalance.

No other filter, target, stop or exit is tested in this document. Any further variant is a new
hypothesis with a new pre-registration.

## 4. Costs and constraints (fixed)

- Spread: each instrument's bar `spread` column converted with its MT5 spec `point`/`tick_value`;
  zero-spread bars filled with the symbol's median recorded spread. Charged at entry and at
  every monthly rebalance (turnover × spread).
- Swap: indices and crypto are charged per night from the account's measured schedule where
  available; gold/silver/FX are swap-free on this account (verified in the deal history). An
  explicit `SWAP_BP_DAY` assumption is recorded in the output per instrument.
- Sizing: MT5 `min_vol`, contract size and the 3.5% minimum-lot cap from the live spec. For each
  instrument, report whether the minimum lot is affordable at **$419** and at **$5,000** equity.
  No leverage beyond the broker minimum is assumed.
- No compounding, no reinvestment of P&L: simple sum of per-unit returns, so the drawdown
  columns describe the leverage, not a forecast.

## 5. Windows and pass rule (fixed)

- **Selection:** everything except the last 20 % of dates.
- **Holdout:** the last 20 % of dates, viewed once.
- **Pass (all required):** OOS t ≥ 2.0 for the basket; holdout net return ≥ 0; deflated Sharpe
  ≥ 0.95 counting the two variants; and at least 4 instruments affordable at the target equity.
- **If it fails:** report the verdict, change nothing. No re-cut, no removal of a bad instrument
  after seeing its result (that would be selection on the holdout).

## 6. Honest scope

Even a pass would not be an *edge* in the predictive sense — it would be a decision to accept
asset beta, with its full drawdowns. At ~$419 the minimum lots may make the book structurally
uninvestable regardless of the return result; the sizing column is the deciding answer, not the
t-stat. This study does not change the engine, the sleeves, config, or any order path.
