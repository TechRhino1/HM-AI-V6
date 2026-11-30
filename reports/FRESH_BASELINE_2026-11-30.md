# Fresh baseline: real-MT5 grid of the current code (2026-11-30)

## Run
- `python tools/revalidate.py --workers 2 --no-promote`, 2026-11-29 23:42 → 2026-11-30 02:04 local. DRY_RUN, nothing promoted.
- Commit `3de6290` + local edits (fingerprint `9959f6b0b905`, data `b13bece4c2caa679`, config `9c25d331ce790741`).
- Data: MT5 real bars (`data/market/real/*_365d.parquet`), 16 symbols. The broker serves only ~69 d of M1 and ~347 d of M5; the shorter real series were used.
- Windows: train 2025-12-20 → 2026-05-26 (3 styles × 16, no SCALP), holdout 2026-05-29 → 2026-11-28 (4 styles × 16). Exit mode `institutional_lock`, hold symbols BTC/ETH/SOL. 384 trials.
- Analysis: `python tools/book_study.py reports/staging/cells/9959f6b0b905` (full output: `reports/staging/book_study_9959f6b0b905.txt`).
- Caveat: the run logged "Could not derive the broker UTC offset", so open times are treated as UTC. Weekday/hour buckets may be shifted 2–3 h.

## Book (non-SCALP)
| window | trades | total R | R/trade | t | win rate | avg win | avg loss | median MFE |
|---|---|---|---|---|---|---|---|---|
| train | 1,536 | −65.7 | −0.043 | −1.70 | 43.2% | +0.91 | −0.77 | 0.57R |
| holdout | 1,840 | −72.8 | −0.040 | −1.72 | 42.3% | +0.93 | −0.75 | 0.56R |

SCALP (holdout only): 857 trades, −79.3R, −0.093R/trade, t −3.61. It stays off.

By style, every style is negative on both windows: DAY_TRADING −0.044/−0.049, H4_SWING −0.099/−0.031, SWING −0.022/−0.023.

## Reproducibility vs the provisional run (`HM_prod_wt/reports/parity_wk`)
- Train: −72.0R provisional vs −65.7R fresh. Consistent.
- Holdout: −8.9R provisional vs −72.8R fresh. The holdout window moved by one week (start 05-24 → 05-31).
  - 1,721 entries are identical in both runs and score −40.7R vs −44.1R. The engine reproduces.
  - The gap comes from the edges: the dropped first week was +20R, and path dependence (one trade blocking the next) added a further swing of about 40R.
- Conclusion: a one-week shift moves the holdout total by about 60R, roughly one standard error of a 1,900-trade book. The provisional "holdout breakeven" was noise around a negative mean.

## Hypotheses
- **H1: no edge in the current intraday signals. CONFIRMED.**
  - Both windows are negative, at t ≈ −1.7.
  - Score buckets are not monotone: the highest (≥95) is −0.048/−0.070, worse than 80–90.
  - Master ELITE is +0.001/−0.100, and HIGH is negative on both windows.
  - Per symbol, only USDCAD (+0.062/+0.133) and XAGUSD (+0.010/+0.033) are positive on both windows. That is 2 of 16, fewer than the ~4 expected by chance, and 7 are negative on both.
- **H2: structural filters A + B. REJECTED as a profit lever.**

  | filter | train | holdout |
  |---|---|---|
  | baseline | −65.7R / 1,536 | −72.8R / 1,840 |
  | A: no CHOCH / BEAR_MARKET_SHORT | −41.6R / 1,318 | −49.3R / 1,575 |
  | B: no Monday | −20.3R / 1,178 | −72.8R / 1,385 |
  | A+B | −1.4R / 1,008 | −52.5R / 1,175 |

  - A improves both windows by about 24R but leaves the book negative.
  - B helps train only. Monday is −45R on train and 0R on holdout, so it does not generalise.
  - A+B is breakeven on train and still −52.5R on holdout.
  - The per-strategy splits do not hold up either: BEAR_MARKET_SHORT is negative on both windows (n = 55/77). CHOCH×TREND_BULL is negative on both, but CHOCH×TREND_BEAR is positive on both.
- **H3: filter mining overfits. CONFIRMED again.**
  - Side: BUY is −0.036 train and −0.125 holdout. SELL is −0.051 train and +0.033 holdout.
  - TREND_PULLBACK×TREND_BEAR is −0.034 train and +0.049 holdout.
  - 55 buckets were tested; at that count a few "BOTH+" buckets are expected by chance.

## Exit structure (where the R goes, both windows alike)
- SL exits cost −1.034R on average: spread and slippage beyond 1R.
- Stagnation time stops (5/20/80 bar) close 196 trades on train and 274 on holdout, at −0.26 to −0.41R each. That is about −64R on train and −87R on holdout.
- TP is reached by only 75 / 90 trades (+2.33 / +2.39R).
- BE/TRAIL exits average +0.84R, and the weekend flatten is +0.24 / +0.19R.
- Median MFE is 0.56R. Most trades never travel far enough for the 2–3R targets.
- The stagnation-stop counterfactual (what those trades would have done) is not in the data. Removing the stops would be a train-mined change, and would need a path replay before any decision.

## Decisions for the plan
- **Step 2 (correctness: stand-down flag, probability layer, weekend gap):** proceed. It is independent of profit, flag-based and default-off.
- **Step 3 (filters):**
  - Filter A meets the pre-registered rule: negative on train with n ≥ 50, a structural reason, and the holdout not worse. Add it only as a default-off `trading.strategy_weight_overrides`.
  - Filter B fails: the holdout does not improve. Do not add a Monday block.
  - Neither makes the book profitable.
- **Step 4 (TSMOM D1):** REJECTED on 2026-11-29 (`reports/TSMOM_STUDY_2026-11-29.md` on branch `claude/wonderful-feistel-e41853`). Swap makes it net negative.
- **Step 5 (intraday index momentum on NAS100/US30):** the one untested hypothesis with long out-of-sample evidence in the literature. It holds no position overnight, so it pays no swap, which removes the cost that killed TSMOM.
- **Live:** no cell meets DSR ≥ 0.95 with positive train and holdout. The account stays on demo.

## What is outside the code
The binding constraint is cost: spread plus swap on a ~$450 account, and minimum-lot granularity. A lower-cost or swap-free account would change the TSMOM result. Today's code changes cannot.

## Step 5 result (2026-11-30)
Both Step 5 hypotheses were REJECTED (`reports/INTRADAY_MOMENTUM_STUDY_2026-11-30.md`):
- Intraday index momentum on NAS100/US30 is −2.3 bp/day net, 0 of 6 years positive. It reverses slightly on this broker's CFDs.
- The D1-trend gate makes the holdout worse.
