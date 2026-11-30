# Intraday index momentum study (2026-11-30)

```
Pre-registered rules (fixed before any return was computed)
- Universe: NAS100, US30; real MT5 M30 bars (provenance MT5_TERMINAL_REAL), deepest history the
  broker serves. Times converted to America/New_York (DST-exact); bar label = bar open time.
- Day: an ET weekday with a 09:30 bar, a 15:00 bar and a 15:30 bar, and a previous day with a 15:30 bar.
- Signal (primary): r1 = close(09:30 bar, i.e. price at 10:00) / close(previous day's 15:30 bar, i.e.
  the 16:00 close) - 1. Variants, reported only and counted as DSR trials (trials = 3):
  first30 = close(09:30 bar)/open(09:30 bar) - 1; r12 = close(15:00 bar)/open(15:00 bar) - 1.
- Trade: sign(signal) at open of the 15:30 bar, exit at its close (16:00 ET). Flat when signal = 0.
  No overnight hold, so no swap (the broker rollover is 17:00 ET).
- Cost: one full spread per trade, spread = max(the 15:30 bar's own spread, today's symbol_info.spread),
  as a fraction of the entry price. Return = side * r_last - cost (fraction of notional).
- Book: equal weight, daily mean over the symbols that traded. Sharpe x sqrt(252). DSR on the daily
  book, trials = 3, variance = across the variants' daily Sharpe.
- Windows: train = days before 2024-07-01, holdout = from 2024-07-01. Years with >= 100
  days count.
- ACCEPT only if (primary): book DSR >= 0.95 AND net positive on train AND on holdout AND positive in
  >= 60% of counted years AND net positive on every symbol.
- Gate (one rule, on the current grid book): keep a trade only if its side = sign of the D1 close-to-close
  252-bar return at the last D1 close before entry. Accept only if it improves train AND
  holdout and the gated book is positive on both.

```

## Last-half-hour momentum

- NAS100 (US100Cash#): 67249 M30 bars 2021-03-18 -> 2026-11-30, 1417 days, median cost 1.14 bp, min lot 0.1 = $0.10/point
- US30 (US30Cash#): 67249 M30 bars 2021-03-18 -> 2026-11-30, 1417 days, median cost 1.06 bp, min lot 0.1 = $0.10/point

| variant | days | mean bp/day | Sharpe | train mean bp (n) | holdout mean bp (n) | DSR |
|---|---|---|---|---|---|---|
| primary | 1417 | -2.33 | -1.69 | -2.84 (820) | -1.63 (597) | 0.0 |
| first30 | 1417 | -2.04 | -1.55 | -2.44 (820) | -1.50 (597) | 0.0 |
| r12 | 1417 | -0.10 | -0.07 | +0.82 (820) | -1.35 (597) | 0.024 |

Primary per symbol (net):

- NAS100: 1417 trades, mean -2.61 bp, Sharpe -1.40, hit rate 46.2%
- US30: 1417 trades, mean -2.05 bp, Sharpe -1.48, hit rate 45.4%

Primary per year (net, sum of daily bp): 2021 -878, 2022 -883, 2023 -345, 2024 -429, 2025 -578, 2026 -190

**Verdict: REJECT**

- FAIL DSR >= 0.95: DSR 0.0
- FAIL train > 0: -2.84 bp
- FAIL holdout > 0: -1.63 bp
- FAIL >= 60% years > 0: 0/6
- FAIL every symbol > 0: NAS100 -2.61 bp, US30 -2.05 bp

## D1 trend gate on the grid book (`reports/staging/cells/9959f6b0b905`)

| window | book R / n | gated R / n | gated e | gated t | dropped R / n |
|---|---|---|---|---|---|
| train | -65.7 / 1536 | -30.1 / 852 | -0.035 | -1.05 | -35.6 / 684 |
| holdout | -72.8 / 1840 | -104.9 / 972 | -0.108 | -3.62 | +32.1 / 868 |

## Conclusion
- **Last-half-hour momentum: REJECT.** It fails every pre-registered check.
  - Gross of costs it is already negative: NAS100 −1.46 bp/day, US30 −1.00 bp/day.
  - corr(r1, r_last) is −0.057 / −0.069. On these CFDs in 2021–2026 the effect is a mild reversal, not momentum, so the published pattern does not hold in this sample.
  - Trading the reverse would be selected after seeing the result. Even then, about +1.2 bp gross minus the ~1.1 bp spread leaves roughly 0. Not built.
- **D1-trend gate on the intraday book: REJECT.**
  - Train improves (−65.7R → −30.1R), but the holdout gets worse (−72.8R → −104.9R, t −3.62).
  - The trades it drops are +32.1R on the holdout. The gate is not stable.
- **No live code, setting or order path was touched.** The study is `tools/intraday_momentum_study.py`, tested in `tests/test_intraday_momentum_study.py`.
