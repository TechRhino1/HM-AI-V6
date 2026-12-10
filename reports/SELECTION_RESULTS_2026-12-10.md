# Selection study results: 0 of 976 cells pass (2026-12-10)

Pre-registration: `reports/SELECTION_PREREG_2026-12-10.md`. Freeze: `research_out/prereg/FREEZE_2026-12-10_selection.json`.
Run once. Outputs: `research_out/selection/selection_cells.csv` and `selection.json`.

## Data
- The engine's own setups, 365 days to 2026-12-10, real MT5 bars, replayed with live exit management.
  - 16 symbols, SWING (H1) and DAY_TRADING (M15), targets 1.5/2.0/2.5/3.0R.
  - 1,747,976 rows (`research_out/selection/trades_365d.parquet`).
- R is net of spread, slippage and the broker's overnight swap.
- One trade per cell per UTC day.
- Selection window: before 2026-08-10. Confirmation window: after it.

## Result
976 cells tried (symbol × style × width × {ALL, session, strategy}). **0 passed every gate.**

| Gate | Cells passing |
|---|---|
| 1. n_sel ≥ 40 | 976 |
| 2. t ≥ 2 at 1x cost | 20 |
| 3. t ≥ 2 at 1.5x cost | 16 |
| 4. ≥ 60% of months positive | 91 |
| 5. beats the random-draw 95th percentile | 323 |
| 6. deflated Sharpe ≥ 0.95 | **0** |
| 7. confirmation n ≥ 10, mean > 0 at 1x and 1.5x | 543 |

Best near-misses (6 of 7 gates; all fail the deflated Sharpe):

| Cell | n_sel | E sel (R) | t | E confirm (R) | DSR |
|---|---|---|---|---|---|
| XAUUSD SWING 3.0R, TREND_PULLBACK | 138 | +0.41 | 2.88 | +0.09 | 0.08 |
| USDCAD SWING 2.5R, LATE session | 201 | +0.30 | 2.84 | +0.12 | 0.01 |
| USDCAD SWING 2.5R, ALL | 206 | +0.25 | 2.35 | +0.05 | 0.00 |
| USDJPY DAY 2.0R, ALL | 207 | +0.18 | 2.34 | +0.18 | 0.00 |
| GER40 SWING 1.5R, RANGE_MEAN_REVERSION | 89 | +0.23 | 2.24 | +0.23 | 0.13 |

With 976 tries, t ≈ 2.8 is about what the best cell shows by chance. The confirmation means are all smaller than the selection means.

## Verdict
No cell is routed. The engine's own setups have no subset that clears costs with significance after correcting for how many were tried.
The honest gate (`gates.consistent_probability_gates`) stays the only change: it lets a setup through only where the measured binary-equivalent win rate clears break-even plus 0.03.
In the 5–9 Dec journal, 48 setups cleared that gate (crypto at 1.5R, ETHUSD swing). None of them also cleared every other recorded gate.
SCALP has no measured base rate (32,689 rows), so it cannot pass.

USDCAD and USDJPY-day are the cells to watch: re-run on the next 4 months, as a fresh test, before routing anything.
