# Intraday edge study: pre-registration (written 2026-12-01, before any result)

Context: every style of the current book loses on fresh real-MT5 grids (train −181.7R, holdout −243.5R);
TSMOM D1 (swap), last-half-hour index momentum and the D1 trend gate were already rejected. These three
published intraday effects have not been tested on this broker. Each is tested as its own book, net of
this broker's real per-bar spread, before any code is built into the engine.

## Data
Real MT5 M5 bars (XM), deepest history the terminal returns (`*_M5_5475d.parquet`, provenance checked).
Holdout = the last 12 months (2025-12-01 → end of data). Train = everything before. Times are UTC;
sessions use exchange time zones so DST is handled.

## Costs
Bars are bid prices. A long pays the entry-bar spread, a short pays the exit-bar spread (real per-bar
`spread` column), plus 0.5 pip slippage per round trip (the backtest engine's figure). No trade is held
through the 17:00 New York rollover, so no swap is charged.

## Studies (rules fixed now; no variants are tried)
- **S1 opening-range breakout** (Zarattini & Aziz 2023), NAS100, US30 (09:30 New York), GER40 (09:00
  Berlin), UK100 (08:00 London). First 5-min bar up → long, down → short (flat bar: no trade), entry at
  the next bar's open, stop at the first bar's opposite extreme, exit at the cash close (16:00 NY,
  17:30 Berlin, 16:30 London) or the stop. Result in R (risk = entry − stop) and in bp.
- **S2 London 4pm fix reversal** (Krohn, Mueller & Whelan; Bank of Canada SWP 2021-48), EURUSD, GBPUSD,
  AUDUSD, NZDUSD, USDCAD, USDCHF, USDJPY. If the USD rose from 10:00 to 16:00 London, sell USD at the
  16:00 London bar open; if it fell, buy USD; exit at the 16:00 New York bar open. Result in bp.
- **S3 crypto session reversal** (MDPI JRFM 2025, Reversal at 08:00 UTC), BTCUSD, ETHUSD, SOLUSD. Trade
  the 08:00→20:00 UTC session against the sign of the previous 20:00→08:00 UTC return. Result in bp.

## Acceptance (per study, all symbols pooled)
1. Train: net mean per trade > 0 with t ≥ 2.0.
2. Holdout: net mean per trade > 0.
3. Net positive in at least 60% of calendar years.
A study that passes is the only one built into the engine (as a switchable style, off by default, then
demo forward test under the plan's forward rules). A study that fails is reported and dropped; its
symbols are not cherry-picked.
