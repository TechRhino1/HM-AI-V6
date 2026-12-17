# Fresh forward evidence and the equity gate — 2026-12-16

## 1. Why this is a separate research round

`reports/PROFIT_RESTORE_2026-12-16.md` restored the only portfolio with measured positive
expectancy and `reports/ALLOCATOR_V2_RESULTS_2026-12-16.md` rejected the v2 allocator at its
pre-registered Gate 1. This round asks a narrower question: **is there anything in the fresh,
not-yet-used evidence that can improve profit now**, without re-cutting the consumed
2015–2026 history?

Tool: `python -m tools.research.fresh_shadow_scan` (descriptive only; it promotes nothing).
Output: `research_out/fresh_shadow_scan/fresh_shadow_scan.json`.

## 2. Live paper-lab evidence is far too thin to promote anything

| Journal | Trades | Days | Mean net % | t (trade) | t (day-clustered) | 1st half | 2nd half |
|---|---|---|---|---|---|---|---|
| lab_crypto_trend_h4 | 6 | 3 | +1.31 | 1.69 | 1.64 | +0.41 | +2.22 |
| lab_btc_us_hours_short | 6 | 6 | +0.25 | 0.50 | 0.50 | +0.43 | +0.08 |
| lab_nas100_noise_band | 7 | 6 | +0.07 | 0.36 | 0.35 | −0.22 | +0.29 |
| lab_eurusd_ny_long | 9 | 9 | −0.03 | −0.92 | −0.92 | −0.07 | −0.00 |
| gold_asia (shadow) | 11 | 11 | −0.11 | −0.60 | −0.60 | −0.07 | −0.15 |
| usdjpy_carry (shadow) | 4 | 4 | −0.07 | −0.53 | −0.53 | −0.17 | +0.03 |
| index_ibs (shadow) | 5 | 3 | −0.61 | −0.81 | −0.63 | −0.55 | −0.65 |

The best-looking candidate (`lab_crypto_trend_h4`) has **6 trades over 3 days** and had already
failed its own pre-registered out-of-sample test (`GOLD_LOCK_SOL_PREREG_2026-12-15`: check-years
n=17, +0.57R, t 0.93). Six fresh trades cannot overturn that. **No rule is promoted.** Any
candidate that looks good must be pre-registered first and judged only on trades dated after
that pre-registration.

## 3. Live real P&L since the restoration

From `/api/strategies` (demo account (number withheld), equity ~$419.56):

| Sleeve | Mode | Real closed | Real P&L |
|---|---|---|---|
| gold_asia | real | 8 | **−$58.90** |
| index_ibs | real | 0 | $0.00 |
| usdjpy_carry | real | 3 | **+$4.19** |

Gold is the only sleeve losing real money, and it is also the one the account cannot carry.

## 4. The fix actually made: enforce the documented equity gate

`jarvis/forward_tests/modes.py:NEEDS_EQUITY` already records the equity at which each sleeve's
minimum lot fits the risk cap (gold **$440**, IBS $315, USDJPY $137, dip-buy unproven) — but it
was **display-only**. Gold therefore kept trading below $440, where its
`stop_pct_for_equity` compresses the stop into roughly one bar of market noise. The gold study
itself records that the session's median M5 range is ~0.10% and a stop near 0.35–0.42% is only
a few bars wide.

`real_allowed()` — the actual order gate used by all four sleeves — now refuses real orders
when `account_equity() < NEEDS_EQUITY[module]`. `account_equity()` fails safe: when equity
cannot be read, the gate does not block and the existing per-order sizing cap remains the final
guard. Dashboard and kill-switch reads (`latch=False`) report the reason without writing state.

Effect: below $440 gold runs shadow only (its paper journal keeps accumulating evidence); at
$440 it becomes real again automatically. IBS and USDJPY are unaffected at ~$419. This removes
the worst loss source without switching the operator's gold sleeve off.

## 5. Verification

- 37 tests across forward-test modes, allocator v2, allocator v1, strategy API and dashboard
  status pass, including a new test that pins the equity gate at $419 (blocked), $500 (allowed)
  and unknown equity (fail-safe).
- No strategy threshold, target, gate or exit was tuned. No rule was promoted from the fresh
  scan. No config or order path outside `real_allowed` was changed.

## 6. Honest verdict

This round does not create an edge. It removes a **known, measured loss source** (gold trading
below its affordable stop) from a portfolio that already has positive expectancy on research
data. The remaining constraints are unchanged: fresh forward evidence must reach its 2027
verdicts, and the account must carry the minimum lots. No amount of parameter tuning substitutes
for either, and the research above shows why.
