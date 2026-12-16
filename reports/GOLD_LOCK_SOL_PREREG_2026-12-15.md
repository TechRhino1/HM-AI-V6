# Pre-registration: gold Asia profit lock and SOL H4 trend (2026-12-15)

**Why.** Both run on demo unproven. The user asked for a version that makes money rather than switching them off.
Written before any of the runs below. Honesty note: per-year results for both, through 2026, were already printed
on 2026-12-14 (`scratch/a14_replay.py`), so no year here is truly unseen. The demo record stays the real test.

Data: real XM M5 bars (`tools/research/data.bars`), spread from the bars, swap charged per night.

## Gold Asia (long 01:00-10:00 broker, account-sized stop)
The base rule passed its own pre-registration (t 3.40). The question is only the lock on the real leg.
At $428 the stop is ~0.42% of price; the median M5 bar range in that session is 0.10% (p75 0.15%), so the current
0.35R trail (~0.15%) sits inside one bar of noise.

Candidates, all at stop 0.42% (also reported at 0.37% and 0.55%, not judged):
- G0 no lock (the rule that passed).
- G1 current lock: entry+0.05R at peak 0.70R; from 1.0R, max(0.45R, peak-0.35R).
- G2 break-even only: entry+0.05R once peak reaches 1.0R.
- G3 wide trail: from peak 1.5R, stop at peak-1.0R.
- G4 volatility trail: from peak 1.0R, stop at peak - 3 x the median M5 range of the previous day's session.

Metric: net % per trade, paired against G0 on the same days. Drawdown is reported, never the deciding test.
Selection 2012-2022; check 2023-2026-11.
**Pass:** paired mean above G0 in selection with t >= 2, still above G0 in the check years, worst day no worse.
**Default:** if no candidate passes, G0 is the winner (the lock is removed; gold keeps trading).
A winner using a trail under 1R is re-checked on M1 before use (the replay updates once per M5 bar; live every 10 s).

## SOL H4 trend (EMA 20/50 cross, ADX >= 20, stop 2 ATR capped 6%, target 4.5R, held overnight)
Candidates:
- S0 the module as it stands.
- S1 S0 plus H4 EMA(200) filter: buys only above it, sells only below.
- S2 S0 with a 3R target.
- S3 S0 plus D1 EMA(50) filter on the last closed day.
- S4 H4 Donchian(20) close breakout instead of the cross, same stop and target.
Long-only is not tested: BUY vs SELL was already seen on the full sample.

Selection 2021-09 to 2024-12: pick the best mean R among candidates with the same sign on all four H4 grid offsets
(0-3 h). Check 2025-01 to 2026-11, run once.
**Pass:** check-years mean R above 0 net, t >= 2, and above S0. With ~25 trades in the check years a real edge of
this size will rarely reach t 2; a fail is the expected outcome and is reported as such.
**If it fails:** the module stays on demo as it is and the user decides; no re-cut of these years.

## Results (run once, 2026-12-15; `scratch/r15.py`, output `scratch/r15.out`)
**Gold, stop 0.42% (judged), net % per trade, paired against G0 (no lock):**

| | 2012-2022 mean | vs G0 (t) | 2023-2026 mean | vs G0 (t) | 2026 total |
|---|---|---|---|---|---|
| G0 no lock | +0.0098 | | +0.0547 | | +19.04% |
| G1 lock of 2026-12-14 | +0.0147 | +0.0049 (1.12) | +0.0446 | -0.0101 (-0.82) | +7.90% |
| G2 break-even at 1R | +0.0098 | +0.0001 (0.05) | +0.0478 | -0.0069 (-0.99) | +13.87% |
| G3 trail 1R from 1.5R | +0.0109 | +0.0011 (0.41) | +0.0566 | +0.0019 (0.23) | +17.85% |
| G4 volatility trail | +0.0088 | -0.0009 (-0.23) | +0.0476 | -0.0070 (-0.66) | +11.24% |

No candidate passes; worst day is the same for all (-0.565%, a gap through the stop). **G0 wins by default:**
the lock is removed from `jarvis/forward_tests/gold_asia.py`. The 0.37% and 0.55% stops tell the same story.

**SOL:** S0 +0.19R, S1 +0.33R, S2 +0.31R, S3 +0.24R (all positive on the four grid offsets), S4 mixed.
Chosen S1 (H4 EMA200 side filter). Check 2025-01 to 2026-11: S1 n=17, +0.57R, t 0.93; S0 n=28, +0.29R, t 0.64.
**Fails** (t below 2). The module is unchanged and stays on demo; the user decides on S1.

## Addendum, written before its runs (2026-12-15)
**Gold correction.** The position monitor does manage FT_ trades (since 2026-12-04): XAUUSD runs `institutional_lock`
(+1R: 0.3R floor, 0.7R trail) and `gated_forward_entry` adds a 2.5R target. So removing the module's own lock did not
give G0 live. Extra rows, same metric and pass rule: G5 monitor lock, G6 2.5R target only, G7 both. G0 stays the default.

**Crypto hold list.** BTC/ETH/SOL have held to the original stop/target since 2026-11-24 (168 live trades, 48 h paths).
The daily flatten at 21:45 UTC (2026-12-10) now cuts those paths, so the choice is re-measured on every clean closed
live crypto trade, M1 bars, path ended at the first flatten after entry. Candidates: H hold; L the shipped lock
(+1R, 0.3R floor, 0.7R trail); W a wider lock (+1.5R, 0.3R floor, 1.0R trail).
**Rule (the bar that put crypto on hold):** switch only if the candidate beats H in both chronological halves;
if both L and W do, take the higher total. Day-clustered t is reported. Trades since 2026-11-24 are shown separately.

### Addendum results (`scratch/r16.py`, `scratch/r16_gold.py`)
**Crypto, 178 live trades (2026-09-25 to 12-14), path ended at the daily flatten, total R:**

| | total | 1st half | 2nd half | vs hold, halves | day-clustered t |
|---|---|---|---|---|---|
| H hold | -27.5 | -39.7 | +12.3 | | |
| L shipped lock | -31.3 | -41.3 | +10.0 | -1.6 / -2.2 | -0.23 |
| W wider lock | -21.9 | -37.3 | +15.5 | +2.4 / +3.2 | 0.73 |

W passes the rule and is applied to engine crypto trades (not FT_: with no daily flatten, hold +48.8 vs W +18.7).
The gain is small and not significant, and the entries still lose under every exit. Only 15 trades are newer than
the hold decision; they are level (+1.4 each).

**Gold at 0.42%, 2026 total:** G0 +19.04%, G5 monitor lock +12.15%, G6 2.5R target +9.63%, G7 both +9.33%. None beats
G0 at t >= 2 in 2012-2022 and all are below it in 2023-2026, so G0 stays: the monitor now holds FT_GAS and the 2.5R
target is no longer added to it.

## Addendum 2, written before its run (2026-12-15): earlier protection on non-crypto trades
Question from the user: lock profit before the reversal. Candidates are the variants fixed on 2026-11-27
(`EXIT_VARIANTS`): early_protect (breakeven from a 0.6R peak), ratchet (0.5R trail from 1.5R, 0.4R from 2.5R), both.
Data: all clean closed live non-crypto trades, M1 bars, ended at the daily flatten. Metals shown alone.
**Rule:** switch only if a variant beats the current lock in both chronological halves.

### Addendum 2 results and the gold decision (`scratch/r17_exit.py`, `r17_gold_dd.py`, `r17_out.py`, `r17_peak.py`)
**Non-crypto, 199 live trades, vs the current lock (total -60.1R), by half:** early_protect +1.7 / -6.3, ratchet -1.6 / +2.0,
both -0.3 / -4.9. None passes; the lock is unchanged. No lock at all: -18.6R worse.

**Gold Asia, operator choice:** the user asked for profit locking on gold. At 0.42%, 2012-2026: monitor lock (G5) +76.9%,
t 3.77, max drawdown 14.0%; hold (G0) +76.5%, t 3.15, 12.1%. Level overall; G5 gave up 6.9 points in 2026. The monitor lock
is therefore back on for FT_GAS, against this file's G0 default. The 2.5R target and the 2026-12-14 lock stay off.

**Stop audit, 67 closed trades since 2026-11-24, true M1 peaks:** 16 reached +1R; the stop moved on 12. The four others:
two crypto (hold list, fixed), one FT_GAS on 12-03 (FT_ not managed then), one FT_GAS on 12-14 moved by its own module.

**Refused gold setups 2026-12-01 to 12-15** (own entry/stop/target, one at a time, closed at the flatten): 404, -61.7R
(-0.15R each). All symbols: 2,385 refused, -212.7R (-0.09R each, day-clustered t -2.31). The gates were not loosened.
