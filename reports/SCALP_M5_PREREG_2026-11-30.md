# SCALP (M5) root-cause study: pre-registration (written 2026-11-30, before any train result)

## Data
Real MT5 bars. M1 history now reaches 2025-11-30 (terminal "Max bars in chart" raised from 100k).
Windows as every other grid: train 2025-12-20 → 2026-05-26, holdout 2026-05-29 → 2026-11-28.
Before this, SCALP had no train window and a 66-day holdout (857 trades, −79.3R, t = −3.6).

## Diagnosis already measured (66-day holdout, so it chooses nothing)
- Gross edge before costs −0.066R/trade (t = −2.41): the entries are wrong on average.
- Costs −0.093R/trade; ETHUSD 0.25R, UK100 0.20R, GER40 0.13R, NAS100 0.12R, BTCUSD 0.01R.
- 45-min stall exit closes 70% of trades; holding them to SL/TP instead: −180R → −142R.

## Hypotheses (each its own switch, default = today's behaviour)
- **H1 cost gate.** Skip a SCALP entry when the spread at decision time exceeds 5% of the stop distance.
  Rationale: at M5 the stop is a few spreads wide, so cost alone is −0.1 to −0.25R. (Amended before any
  result: commission is 0 in every symbol profile and backtest slippage is a flat 0.5 pip, so the spread is
  the only cost the engine knows at decision time, live and in the backtest alike.)
- **H2 stall exit.** Hold SCALP to its stop/target instead of closing at 45 min when not in profit.
- **H3 no trend-pullback on M5.** SCALP candidates exclude TREND_PULLBACK / TREND_FOLLOWING (literature:
  short-horizon returns mean-revert; 76% of SCALP trades are TREND_PULLBACK and gross edge is negative).

No other variants (thresholds, symbol lists) are tried. 5% in H1 is fixed now.

## Acceptance (per hypothesis, then the combination of the accepted ones)
1. Chosen on train only: train R improves by more than 2 standard errors of the baseline train mean × n,
   with n ≥ 50 trades left.
2. Holdout measured once: holdout R not worse than baseline.
3. **"Profitable" is claimed only if** the accepted combination has train R > 0 AND holdout R > 0.
   Otherwise the report says SCALP is not profitable, and SCALP stays as it is (the user asked not to
   switch it off); the accepted loss-reducing switches are offered for demo only.
