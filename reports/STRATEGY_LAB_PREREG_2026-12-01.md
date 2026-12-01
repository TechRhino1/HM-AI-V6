# Strategy lab: per-symbol, walk-forward strategy selection (pre-registration, 2026-12-01)

Written before any result. Goal (user, 2026-12-01): change the strategies where they are the problem,
customised per symbol and dynamic, profitable wherever that is possible, proven on real results.

## Data and costs
- Real XM MT5 M5 bars, deepest history (`*_M5_5475d.parquet`, manifests MT5_TERMINAL_REAL): FX, metals and
  indices from 2011-12, BTCUSD 2013, ETHUSD 2016, SOLUSD 2021. Resampled to H1, H4 and D1 on the broker
  clock (day = 17:00 New York to 17:00 New York).
- Signal on a bar's close, filled at the next bar's open. Spread: the real spread of the fill bar's first
  M5 bar; half of it (plus half of 0.5 pip slippage) per unit of position change, so a round trip pays one
  spread + 0.5 pip. (Amended before any result: the first draft charged a full spread per side.)
- Swap: today's `symbol_info` swap_long/swap_short (snapshot `data/market/real/broker_specs.json`),
  charged on every position held through the 17:00 NY rollover, triple on the broker's triple day.
  Positive swap is credited. Today's rates are applied to all history (MT5 has no swap history).

## Strategy library (24 configurations × H1, H4, D1 = 72 per symbol; nothing added after results)
Each is run "both sides" and "long only".
- `DONCHIAN n` (Turtle-style trend), n ∈ {20, 55, 100}: enter on a close beyond the prior n-bar high/low,
  exit on a close beyond the prior n/2-bar opposite extreme.
- `MA f/s` trend, (f, s) ∈ {(20, 100), (50, 200)}: sign(EMA f − EMA s).
- `TSMOM L`, L ∈ {63, 126, 252} bars: sign of the L-bar return.
- `RSI2 k` (Connors mean reversion), k ∈ {10, 5}: long when RSI(2) < k and close > SMA200, exit when
  close > SMA5; short mirror (RSI(2) > 100−k, close < SMA200, exit close < SMA5).
- `BOLL n/z` mean reversion, (n, z) ∈ {(20, 2.0), (50, 2.5)}: enter against a close beyond ±z standard
  deviations of the n-bar mean, exit when the close crosses the mean.

## Walk-forward (the "dynamic" part)
- 12-month blocks ending each 30 November. For each block, the configuration with the best net Sharpe
  (daily net returns) over the previous 3 blocks is traded in that block. If no configuration is net
  positive there, the symbol stands aside for the block. The block being traded is never seen when choosing.
- Out-of-sample (OOS) = all such blocks up to 2025-11-30. Holdout = the block 2025-12-01 → 2026-11-30,
  traded with the configuration chosen on the 3 blocks before it; looked at once.

## Acceptance, per symbol
1. OOS daily net returns: mean > 0 with t ≥ 2.0.
2. At least 60% of OOS blocks net positive.
3. Holdout block net positive.
A symbol that passes is deployed to the demo account as a forward test (its configuration re-chosen by the
same rule on the latest 3 blocks), customised per symbol. A symbol that fails trades nothing new. No
re-runs with other libraries, windows or thresholds.
