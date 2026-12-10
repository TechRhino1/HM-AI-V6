# Selection study: pre-registration (2026-12-10)

**Question:** among the setups the engine itself produces, which cells clear costs reliably enough to trade more of them?

This is not a new strategy family. Rounds 3–8 and the 2 Dec style redesign tested outside rules; meta-labeling never added value. This study only asks where the engine's own setups already earn their costs.

## Data
- **Bars:** real MT5 bars, the 365-day cache (`data/market/real/<SYM>/<SYM>_<TF>_365d.parquet`, refreshed 6 Dec 2026), covering 2025-12-10 to 2026-12-04.
- **Candidates:** the production scanner (`tools/scan_signals.scan_one`, `jarvis.backtesting.signal_scan`) run on 10 Dec 2026 over those bars, H1 for SWING and M15 for DAY_TRADING. Every directional setup it emits is included, whatever the engine's gates decided.
- **Replay:** `tools/audit_trade_quality.py --window 365 --rows-out research_out/selection/trades_365d.parquet`.
  - Each candidate is replayed through `trade_simulator.simulate_trade` at targets of 1.5, 2.0, 2.5 and 3.0R.
  - Costs: the fill includes the spread, plus 0.5 pip of slippage.
  - `cost_r` = (spread + slippage) / stop distance.
  - Each trade's R is net of the broker's overnight swap (`swap_r`, from `broker_specs.json`) as well as spread and slippage.
  - The same run writes `reports/trade_quality_audit_365d.json`, the base rates the live consistent gate reads.
- **Disclosure:** that run prints each symbol's all-setups result at 1.5R before the freeze. That is the aggregate only, not any cell below. The aggregates have been known since the 14 Nov audit (negative almost everywhere).

## Cells (the full grid; nothing is added after the freeze)
- **Grid:** symbol × style (SWING(H1), DAY_TRADING(M15)) × target width (1.5, 2.0, 2.5, 3.0) × one conditioner:
  - `ALL`;
  - `SESSION` ∈ {ASIA 00–07, LONDON 07–12, NY 12–17, LATE 17–24 UTC}, from the candidate bar's UTC hour;
  - `STRATEGY` = each engine strategy name with at least 40 selection-window days in that symbol × style × width.
- **One trade per cell per UTC day:** the first candidate of the day. The scanner repeats a setup on every bar, so counting them all would inflate n and t.
- **Only cells with at least 40 selection-window trades** are evaluated. All of them count as trials for the deflated Sharpe.

## Windows
- **Selection:** before 2026-08-10, about 8 months.
- **Confirmation:** from 2026-08-10, about 4 months. It is read once, after the run.

## Gate: all seven must hold for a cell to PASS
1. n ≥ 40 in the selection window.
2. Mean R > 0 and t ≥ 2.0 in selection, at 1x cost.
3. Mean R > 0 and t ≥ 2.0 in selection at 1.5x cost, i.e. each trade's R minus a further 0.5 × cost_r.
4. At least 60% of selection months positive, with at least 5 months.
5. **Beats random selection:** the cell's selection mean is above the 95th percentile of the mean of 2,000 random draws of the same size from the same symbol × style × width `ALL` set (seed 20261210). For `ALL` cells the benchmark is 0R.
6. Deflated Sharpe ≥ 0.95 (`tools.research.stats.deflated_sharpe`; trials = every eligible cell's selection per-trade Sharpe).
7. **Confirmation:** n ≥ 10, mean R > 0 at 1x and at 1.5x cost.

## What a PASS means, and what it does not
- **If a cell passes:** it is a candidate for more trades, routed through existing machinery only (`gates.deployment_overrides` or the calibration "earned" state).
  - Routing needs the operator's approval of the settings change.
  - The cell trades at its confirmed width on demo, under every other gate and risk cap.
  - It is judged again after 30 demo trades by the calibration's stop rules.
- **Limits:**
  - One year of data.
  - The candidate scanner is the current code, applied to past bars.
  - The H1 scanner's higher-timeframe view comes from the same bars.
- **If nothing passes,** the report says so and nothing is routed.

## Freeze
`python tools/research/selection.py --freeze` hashes this file, `tools/research/selection.py`, `tools/audit_trade_quality.py` and the rows parquet into `research_out/prereg/FREEZE_2026-12-10_selection.json`. The run refuses if any of them changed.
