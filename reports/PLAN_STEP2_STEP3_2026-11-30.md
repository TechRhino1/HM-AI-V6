# Plan Steps 2 and 3: switches, parity proof and grid results (2026-11-30)

All grids: real MT5 bars (`--no-fetch`, cache from the Step 1 fetch), `--end 2026-11-28`.
Train 2025-12-20 → 2026-05-26, holdout 2026-05-29 → 2026-11-28, same as
`reports/FRESH_BASELINE_2026-11-30.md` (Step 1 fingerprint `9959f6b0b905`). Non-SCALP book.

## New settings (all off by default; `config/settings.json` → `trading`)

| Setting | Default | Effect |
|---|---|---|
| `stand_down_when_no_candidate` | `false` | Plan item 18. `true`: when the regime filter removes every candidate, return NO_STRATEGY instead of forcing TREND_PULLBACK. |
| `probability_layer` | `"bayes"` | Plan item 16. `"logodds"`: shrink the calibrated P(win) toward the honest base rate in log-odds (`w = clamp(50/(n+50), 0.25, 0.75)`), blend the online ML 50/50 only after 100 trained trades (`training_steps >= 110`). The honest-base-rate +5% cap is kept on both. |
| `disabled_strategies` | `[]` | Plan Step 3 filter. Listed strategies are never candidates (and never force-fallback). Strategy code stays. |

Both probability methods are journalled on every trade (`trade_records.reasoning.win_p_bayes / win_p_logodds`).
`python tools/probability_layer_brier.py` scores them on the same closed trades. Pre-registered rule:
switch to `logodds` only when n ≥ 100 and the 95% bootstrap upper bound of Brier(logodds) − Brier(bayes) < 0.
The 170/171 journal split the plan named cannot be replayed: those rows do not hold the layer's inputs.

Weekend gap fix (no switch, a correctness fix): `data_feed._is_weekend_gap` now uses the New York 17:00
close/reopen in `America/New_York`, so it moves with DST. Before, it hard-coded 21:00 UTC, which in winter
marked Friday 21:00–22:00 UTC as closed and Sunday 21:00–22:00 UTC as open.

## Parity: defaults reproduce Step 1 exactly

Grid with every switch at its default, 4 symbols (EURUSD, XAUUSD, NAS100, BTCUSD) × all styles × train
and holdout, fingerprint `3512fb0e28dd`: **28 of 28 cells identical to Step 1 trade by trade**
(open time, side, R). 0 different.

## Step 2: `stand_down_when_no_candidate = true` (full grid, fingerprint `7182990eee09`)

| | train n | train R | holdout n | holdout R |
|---|---|---|---|---|
| Step 1 | 1,536 | −65.67 | 1,840 | −72.83 |
| stand-down | 1,536 | −65.67 | 1,840 | −72.83 |

Identical. Step 1 has no TREND_PULLBACK trade in a RANGE regime: the forced fallback does fire, but a
later gate always rejects it, so it never became a trade. Acceptance ("train not worse") passes trivially.
Effect is on the decision log only (NO_STRATEGY instead of a rejected TREND_PULLBACK).

## Step 3: `disabled_strategies = ["CHOCH_STRUCTURAL_REVERSAL", "BEAR_MARKET_SHORT"]` (full grid)

Fingerprint `b94a63395c7b`, a real re-run (path-dependent: removed trades free the position slot for others).

| | train n | train R | train t | holdout n | holdout R | holdout t |
|---|---|---|---|---|---|---|
| Step 1 | 1,536 | −65.67 | −1.70 | 1,840 | −72.83 | −1.72 |
| filter A | 1,387 | −51.59 | −1.38 | 1,659 | −49.17 | −1.21 |
| change | −149 | **+14.08** | | −181 | **+23.66** | |

By style (train | holdout R): DAY_TRADING −29.98 | −36.18, H4_SWING −10.96 | −3.55, SWING −10.65 | −9.45.

**Accepted under the plan's rule** (train improves, holdout not worse). The path-dependent gain on train
(+14.1R) is smaller than the Step 1 subtraction estimate (+24.1R), because some of the freed slots were
filled by other losing trades. **The book is still negative on both windows** (t ≈ −1.2 to −1.4): this
filter cuts the loss, it does not create an edge. It stays off by default; turning it on is the
operator's decision.

## Not done / deviations from the plan text

- Strategy disabling is a list, not a weights map (`strategy_weight_overrides`). Same effect for weight 0.
- Monday block (`blocked_entry_weekdays`) not built: it failed the Step 1 train test (see FRESH_BASELINE).
- The ML gate counts `OnlineMLPredictor.training_steps` (starts at 10, persisted), not a new counter.
- The weekend-gap fix has no switch.
