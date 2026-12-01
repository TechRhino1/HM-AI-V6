# SCALP (M5): root cause, fixes and results (2026-12-01)

Pre-registration: `reports/SCALP_M5_PREREG_2026-11-30.md` (written before any train result).
Real MT5 bars, M1 back to 2025-11-30 ("Max bars in chart" raised). Train 2025-12-20 → 2026-05-26,
holdout 2026-05-29 → 2026-11-28, 16 symbols, live exit policy. Baseline fingerprint `bddc299efdea`
(3 holdout cells that crashed on a SQLite lock re-run as `cb85b012c71e`; their train cells reproduced exactly).

## Verdict
**SCALP is not profitable.** No variant is above zero on train, so the pre-registered "profitable" claim
(train R > 0 AND holdout R > 0) is not met. The best variant cuts the loss by ~93% on train and ~83% on holdout.

## Root cause
1. **The entries have no edge.** Gross of costs −0.066R/trade; the higher the score bucket, the worse
   (ELITE −0.18R train). 85% of baseline train trades are TREND_PULLBACK / TREND_FOLLOWING, negative on both windows.
2. **The 45-minute stall exit cuts trades before they can work.** It closes 63% (train) / 69% (holdout) of
   trades, for −295R / −387R (it hides behind the `STAGNATION_TIME_STOP_192/240/360BAR` labels).
3. **Costs.** At M5 the stop is a few spreads wide; ETHUSD loses −0.31R/trade on holdout. ETHUSD has
   0 train trades: its train-window median spread (345 pips) is 1.8× the holdout's, and the backtest
   charges one median spread per window (the rejecting gate was not traced).

## New settings (`config/settings.json` → `trading`; defaults = behaviour before)

| Setting | Default | Tested value |
|---|---|---|
| `scalp_max_spread_to_stop` (H1) | `0` (off) | `0.05`: skip a SCALP entry when spread > 5% of the stop distance |
| `scalp_stagnation_minutes` (H2) | `45` | `0`: hold SCALP to SL/TP (live `position_monitor` and backtest) |
| `scalp_disabled_strategies` (H3) | `[]` | `["TREND_PULLBACK", "TREND_FOLLOWING"]`, SCALP only |

Parity: defaults reproduce the baseline trade by trade, 5 of 5 train cells (GER40, NAS100, UK100, US30, XAUUSD).
Backtest caveat for H1: the spread is one median per window, so the gate varies only with the stop distance;
live it uses the actual spread.

## Results

| Variant | train n | train R | R/trade | t | holdout n | holdout R | t |
|---|---|---|---|---|---|---|---|
| Baseline | 1,638 | −130.1 | −0.079 | −4.19 | 1,934 | −194.4 | −6.02 |
| H2 hold to SL/TP | 1,136 | −76.9 | −0.068 | −2.05 | — | — | |
| H1 cost gate 5% | 1,327 | −81.3 | −0.061 | −3.00 | — | — | |
| H3 no trend strategies | 1,177 | −74.5 | −0.063 | −2.94 | — | — | |
| H1+H2+H3 (exploratory) | 733 | −9.5 | −0.013 | −0.30 | 811 | −32.5 | −0.99 |

Pre-registered acceptance (train gain > 2 SE × n = 62.1R): **H1 +48.8, H2 +53.2, H3 +55.6, none accepted.**
Their holdouts were therefore not run. The combination was not pre-registered (the rule only combines
accepted switches); it is reported as exploratory and its holdout was measured once, with no tuning.

Combination by strategy: CHOCH_STRUCTURAL_REVERSAL 587 train / 651 holdout trades, BEAR_MARKET_SHORT 134 / 118.
The switches interact: reversals need room, so H2 helps most once H3 has removed the trend entries.

## What this means for demo
- Nothing changes until the operator turns a switch on. All three default to the old behaviour.
- The live demo config has filter A (`disabled_strategies: [CHOCH_STRUCTURAL_REVERSAL, BEAR_MARKET_SHORT]`)
  for every style. With H3 on as well, SCALP would have almost no candidates left. Running the combination
  on demo needs filter A to stop applying to SCALP, which is not built.
- A demo trial of the combination would be loss-limiting, not a profit claim (holdout t = −0.99).
