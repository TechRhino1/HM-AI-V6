# Pre-registration: gold SELL scalps (2026-12-13)

**Where it comes from.** In the last 365 days of the engine's M5 setups (`scratch/scalp13`), about 50 cells were read.
The only one above zero after costs with |t| > 2 was XAUUSD SELL at a 2.5R target: +0.086R, t 2.58, 1,738 trades,
one at a time. Gold fell 13% in that window, and selling at the engine's BUY bars also made +0.042R.

**Test, run once.** XAUUSD M5, real XM bars, 2022-12-11 to 2025-12-10. Not scored with this engine rule before;
other gold studies have read this period.
- Setups: `SignalScanner(trade_style="SCALP")` as it stands at commit 214e6fc, each year scanned separately.
- Replay: `tools/audit_trade_quality.replay`, target 2.5R, half a pip slippage, real bar spread (zeros filled with
  the year's median), closed before the 17:00 New York rollover, one open trade at a time.

**Pass, all needed**
1. SELL net mean above 0 with day-clustered t of at least 2.
2. Positive in at least two of the three years.
3. SELL net mean above the control (SELL at the engine's BUY bars, same stop distance).

**If it passes:** propose a demo rule to the user. **If it fails:** no gold scalp rule, and no re-cut of this period
(other targets, hours or filters). BUY is reported, not judged.
