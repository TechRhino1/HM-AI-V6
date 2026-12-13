# Why the bot takes no trades, and what a $100 account can trade (2026-12-12)

## 1. No trades: the gate is right about the engine's setups
- **No edge on any cell.** With the audit fixed (trades closed at the 17:00 New York rollover like live, setups matched to bars by time), 0 of 384 symbol × style × target cells (H1, M15, H4) have a measured edge after XM costs.
- **No edge by direction.** None of 64 symbol × side subsets has day-clustered t ≥ 2 with both halves of the year positive.
- **Overnight holds are not the answer.** The gains from holding (ETH/BTC H4, USDCAD) are one-sided trends of this one year.
- **Conclusion.** The honest gate (`gates.consistent_probability_gates`, break-even + 0.03) refuses every setup. That is the reason for zero engine trades. It is not a bug.

## 2. Practice mode on demo (operator choice 2026-12-12)
- **New setting.** `gates.practice_margin` = 0.0.
  - **Where it applies:** only on a demo engine whose broker account MT5 reports as a demo.
  - **What it does:** the consistent gate admits setups at measured break-even (EV ≥ 0) instead of break-even + 0.03.
  - **Where it never applies:** a real account, an unknown account type, or an unreachable terminal. These keep the honest margin (`settings.practice_margin_for`).
- **Every other gate is unchanged:** spread/stop cost, MTF ladder, arbiter, rollover flatten, blackouts, daily loss budget, drawdown halt, minimum-lot ceiling.
- **Expected effect, measured on the 11-12 Dec journal.** 311 decisions passed every other gate.

  | Margin | Admitted | Mean measured EV |
  |---|---|---|
  | +0.03 (before) | 0 | n/a |
  | **0.00 (now)** | **24** | **+0.016R** |
  | −0.02 | 118 | −0.017R |
  | −0.05 | 180 | −0.060R |

  The journal repeats a setup every scan, so unique trades are fewer than the admitted rows. Most come from gold, NZDUSD and crypto when their markets are open.
- **What practice mode is for.** It produces real demo fills at break-even-or-better measured EV. It is not evidence of profit.
- **Review point.** After 100 closed trades or 4 weeks.

## 3. The research setups measured the wrong trade for SCALP and DAY
- **The cause.** The research scanner (`jarvis/backtesting/signal_scan.py`) evaluated every timeframe as SWING. So the M5 and M15 setups behind the SCALP and DAY_TRADING base rates carried swing-sized stops.
  - Research NZDUSD M5 median stop: about 45–51 pips.
  - Live NZDUSD SCALP stop: about 6.5 pips.
  - Re-scan in SCALP style: 8–9 pips.
- **The fix.** `SignalScanner(trade_style=...)`, with `scan_signals` choosing the live style per timeframe (M5 SCALP, M15 DAY_TRADING, H1 SWING, H4 H4_SWING).
- **What happens next.** M5 and M15 are re-scanned and re-audited, and their base rates replace the current ones. Until then the SCALP and DAY verdicts describe a different trade from the one live takes.

## 4. What $100 can trade
`python -m tools.account_affordability --balance 100 --balance 422` prices one broker-minimum lot at the median stop with live MT5 specs, and compares it with the executor's ceiling (2.5% of balance; gold 3.5–5%).
- **This XM Standard account:**
  - **Corrected 2026-12-13:** $90 fits **12 of 64** symbol/style pairs: scalps on seven FX pairs, ETH, SOL and UK100, and day trades on ETH and SOL. The first version said $100 fits 0 of 64; it used swing-sized stops for scalps.
  - Next in reach: BTC scalps at about $180, ETH swing trades at about $190, gold scalps at about $240.
  - At $422, 44 of 64 fit (first version: 40).
  - Day and swing trades on indices, BTC and silver need about $435–2,500 (silver day trades $6,100).
  - Ten of the 12 pairs that fit $90 are scalps, and scalp orders were off until 2026-12-13. The user then turned them on for demo; a live account still refuses them (`SCALP_DEMO_ONLY`).
- **Why it needs so much.** On Standard, one 0.01 lot of gold is 1 oz ($1 per $1 move), so a $9–18 stop is 9–18% of $100. Trading $100 by hand "works" only by risking that much per trade.
- **XM Micro / Ultra Low Micro.** XM's documents give a round lot of 1,000 units for FX, 1 oz for gold and 50 oz for silver, with a 0.01-lot minimum. That makes the minimum position about 100× smaller than Standard. A $100 account could then size every symbol at 0.5–1% risk.
  - Sizing already reads contract size, tick value and minimum volume live from MT5, so a Micro account needs no sizing change.
  - It may need symbol-name aliases in `symbol_registry` if Micro symbols are named differently.
  - Check before going live: open a Micro demo, then run the affordability report against it.
- **Live accounts and practice mode.** On any live account the honest gate stays on. So a $100 live account would trade only setups with a measured edge, plus the validated forward tests (gold_asia, index_ibs, usdjpy_carry), within `max_real_positions`.

Sources: XM Affiliation Agreement (round-lot definitions), XM Order Execution Policy (0.01 minimum order), XMAU Product Disclosure Statement (micro = 1,000 units).
