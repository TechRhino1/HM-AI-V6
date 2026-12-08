# Round 7 results: pension month-end (US500) and COT extremes (FX#, gold, silver), 2026-12-09

Pre-registration: `reports/ROUND7_PREREG_2026-12-09.md`, frozen as `research_out/prereg/FREEZE_2026-12-09.json`.
Code: `tools/research/round7.py`. Output: `D:\HM_V5.0\research_out\round7\`. One run, two configs, nothing
selected. **Verdict: 0/2 pass.** Both rules are dropped and no variants are run.

| Gate line | A: pension, US500 | B: COT extremes, 7 symbols pooled |
|---|---|---|
| Trades, 2012-01 to 2025-11 | 167 | 1,762 |
| t at 1x / 1.5x cost | 1.55 / 1.50 ✗ | −0.36 / −0.80 ✗ |
| Gross vs cost per trade | 30.4 vs 4.4 bp ✓ | 3.1 vs 5.3 bp ✗ |
| Years positive | 9/14 ✓ | 8/14 (57%) ✗ |
| Recency | +0.50% (2025-03 to 2025-11) ✓ | −5.08% (2021 to 2025-11) ✗ |
| Holdout (2025-12 onward) | −5.00% ✗ | −5.60% ✗ |
| Deflated Sharpe (2 trials) | 0.805 ✗ | 0.143 ✗ |
| Net annual / Sharpe | +3.1% / 0.41 | −0.4% / −0.10 |
| Worst trade | −4.27% | −13.79% |

## Reading
- **A (pension rebalancing):**
  - This is the closest miss of any round: the sign is right, the gross is about 7× cost, and 9 of 14 years are
    positive.
  - The t-stat is still only 1.55. Most of the result comes from 2018 and 2020, both stress years. The holdout
    lost 5%.
  - The whole test sample lies inside the paper's own sample, so even a pass would have been weak evidence.
  - Under the prereg it is dropped. No other day before month end, no threshold on |w − 0.6|, and no other
    holding period will be tried.
- **B (COT extremes):**
  - No edge. The gross is below cost, and only NZDUSD is positive (t 1.13).
  - This matches RBNZ (2018), and the prior was low.

## Data used
- CFTC legacy futures-only COT, 2008–2026.
- FRED DGS10.
- Both are stored in `D:\HM_V5.0\market_traded\external\round7\` and hashed in the freeze.
- Real XM D1 bars, with weekend stub bars dropped as the prereg says.
