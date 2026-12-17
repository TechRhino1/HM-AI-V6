# Long-only beta book — validation result (2026-12-16)

Contract: `reports/LONG_ONLY_BETA_PREREG_2026-12-16.md` (written before any numbers were run).
Raw output: `research_out/long_only_beta/long_only_beta.json`. No threshold was tuned after the run.

## Verdict: FAIL the pre-registered gate — but this is the first positive-looking result in the project

| Variant | OOS t | OOS ann % | Holdout % | Sharpe | Cost %/yr |
|---|---|---|---|---|---|
| **V1 buy-and-hold** | **2.927** | **11.01** | **+64.70** (742 days) | 0.853 | 0.014 |
| V2 SMA200 trend filter | 2.696 | 6.17 | +52.43 | 0.785 | 0.155 |

Selection 2012-03 → 2023-12; blind-ish holdout = last 20 % of dates. Both variants clear the
pre-set **t ≥ 2** and **holdout ≥ 0** bars. This is unlike every signal study in this repository
(0/384 cells, 0/49 configs, 0/976 cells, negative live expectancy on 21/21 symbols).

**It still fails two frozen gates:**
1. **DSR = 0.9376 < 0.95** (counting both pre-registered variants). It misses the multiple-testing
   bar by a small margin; it is not a pass.
2. **Affordability:** at ~$419 only **1 of 7** instruments fits the 3.5 % minimum-lot cap (US500,
   needs $315.69). Gold needs $441.05, NAS100 $1,938, US30 $3,639. At ~$5,000 all 7 fit.

The pre-registration required ≥4 instruments affordable at the target equity, so the book is
**not deployable at the current account size**, independent of the DSR miss.

| Instrument | Min lot notional | Risk at stop | Equity needed |
|---|---|---|---|
| US500 | $736.61 | $11.05 | **$315.69** |
| XAUUSD | $3,649.37 | $15.44 | $441.05 |
| XAGUSD | $2,192.50 | $21.93 | $626.43 |
| UK100 | $1,075.18 | $21.50 | $614.39 |
| GER40 | $2,553.60 | $63.84 | $1,824.00 |
| NAS100 | $2,713.49 | $67.84 | $1,938.21 |
| US30 | $5,094.80 | $127.37 | $3,639.14 |

## What this means

The result is beta, not alpha: it earns money because gold and equity indices rose over
2012–2023, not because the bot predicts direction. Turnover cost is nearly zero (0.014 %/yr)
because it barely trades — the exact opposite of the signal engine's spread churn. Swap drag on
indices (−1.9 bp/day) is already included; gold/silver are swap-free on this measured account.

## Consequence (frozen before the run)

**No change.** The engine, sleeves, config and order paths are untouched. `VALIDATED` is not
set. Per the pre-registration there is no re-cut, no dropping of a weak instrument after seeing
its result, and no threshold relaxation to turn 0.9376 into a pass.

## Legitimate next step (requires a new pre-registration)

A fresh-window forward shadow book for V1, starting from a new cutover, accumulating daily
mark-to-market on the 7 instruments. Promotion would require the same DSR ≥ 0.95 and ≥4
affordable instruments on data not used here — and, realistically, an account near $5,000.
That was not done in this study.
