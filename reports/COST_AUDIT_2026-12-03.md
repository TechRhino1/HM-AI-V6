# Cost, gate and exit audit — 2026-12-03

Question: "there should be some issue in calculation or the methods or strategies, because I can trade manually
with a $100 account without any problem."

**Account audited:** XM MT5 **demo**, login 101059540, server XMGlobal-MT5 5, currency USD (read from
`account_info()`), leverage 1:1000. Deals run 2026-02-15 to 2026-12-02: 7,041 deals, 3,429 positions.

**Spec:** the approved plan. **Frozen spec:** `research_out/prereg/FREEZE_2026-12-03.json` (frozen
2026-12-03T06:18:53Z, git d167a09 plus a hashed working tree).

**Not done:** nothing was deployed, no strategy or mode was changed, `config/settings.json` was not touched,
nothing was restarted and nothing was committed.

## Short answer

1. **There were real calculation errors (section A).** Most of them made the research and the gates *more
   pessimistic* than the account's real costs. All are fixed, either in research code or in live code behind a
   flag that is off.
2. **Fixing them does not produce an edge (sections B and C).**
   - The research re-run with corrected costs, under the frozen rules: 0 of 49 Phase A configs pass (0 of 49
     before). TSMOM is still rejected.
   - Every exit variant loses about −0.2R per trade on the development trades.
   - The probability gates block setups that went on to lose (−0.13R mean), and the corrected gate admits none
     of them.
3. **The manual record on this account does not support "no problem" either.**
   - Positions not opened by the bot (magic 0, 2,393 positions, Feb–Dec) **won 57.3% of the time but lost
     −$9,649.70 net**. The largest losses were GOLD −$3,757 and BTC −$3,049.
   - Bot positions (1,035) won 27.9% and lost −$568.90 net.
   - A high win rate with small winners and large losers is exactly what the gates' break-even maths rejects.
   - Caveat: magic 0 means only "not placed with the bot's magic", so the ledger cannot prove a human placed
     each one. This is also a demo account with balance top-ups (`SetCustomBalance` deals).

## Dataset coverage

Development is before 2026-11-01; diagnostic is 2026-11-01 onward.

The diagnostic period was **already inspected**, and the freeze file lists it. It is diagnostic validation,
**not a holdout and not independent confirmation**. Independent confirmation can only come from forward-shadow
data after the freeze.

| dataset | development | diagnostic |
|---|---|---|
| MT5 deals | 6,611 deals, 3,221 positions, 148 days with deals (2026-02-15..10-31) | 430 deals, 209 positions, 24 days (11-02..12-02) |
| bot positions | 826 on 44 days (2026-08-24..10-30); 591 with a verified initial SL | 209 on 21 days; 208 with a verified initial SL |
| decision journal | **none**: files start 2026-11-19 (`decisions_20261118.jsonl` was already deleted at session start) | 483,000 records over 13 days |
| M1 bars (real XM) | 2015-01..10-31, about 3,050 days per symbol (BTC from 2025-11) | 23 trading days, to 2026-12-02 04:39 |

The journal exists only in the diagnostic period, so no gate threshold was fitted. Thresholds come from
formulas only.

## A. Calculation corrections, before → after

**A-1. MT5 `swap_mode 0` (disabled) was treated as points** (research code; **only partly effective, see A1**)
- Before: research charged swap on gold, silver and FX that the account never paid.
  - Gold: −$278.80 under the old model vs **$0 actual** over 37 position-nights.
  - EURUSD# (26 nights) and USDJPY# (19 nights): $0.
- After: one shared `jarvis/analytics/trade_math.swap_frac` (mode 0 gives 0; unknown modes raise). replay,
  strategy_lab and tsmom_study import it.

**A-2. Probability-gate contradictions** (live code, flag off)
- Before:
  - The honest cap `wr+0.05` sat below the `1/(1+RR)` hurdle, so it could never pass.
  - A +0.18–0.22 margin over break-even, plus the EV gate counting the edge again.
  - The probability and EV gates used different p and RR.
  - EV costs were priced at a clamped 0.01 lot and divided by the 1%-equity target risk.
- After: `decision_engine.consistent_gate`:
  - One `p_used = min(p_cal, Wilson upper at n_eff)`.
  - Gross RR and `c_R` in money (`order_calc_profit` when the terminal is up); `P_BE = (1+c_R)/(1+RR)`.
  - Margin 0.03, applied once.
  - EV is a consistency check: a probability pass with EV ≤ 0 logs an inconsistency and blocks.
  - Reject reason: "history does not support break-even at this RR".
  - The result is always journaled as `consistent_gate`. It replaces the three gates only if
    `gates.consistent_probability_gates` is on (default **false**).

**A-3. Backtest engine costs** (`jarvis/backtesting/engine.py`)
- Before: a $5/lot commission fallback, against the account's actual **0** (all 7,041 deals have commission 0
  and fee 0), and a constant spread.
- After: the profile's 0 stays 0 (overridden only by an explicit constructor value), and per-bar spread is used
  where the data has it (`run_mode_backtest` turns it on).

**A-4. Counterfactual** (`tools/research/counterfactual.py`)
- Before: 782 `EXECUTE` decisions were counted as rejected, and the per-gate failing list was dropped.
- After: EXECUTE, BUY, SELL, TRADE and authorized count as ready. Attribution is per unique setup: by number of
  failed gates, sole failure, and top co-failure pairs, never summed across gates.

**A-5. Initial stop** (`jarvis/data/database.py`, `tools/research/trade_ledger.py`)
- Before: `executed_trades.sl` equals the opening order's SL in only 17.6% of rows, because it holds the *moved*
  stop.
- After: schema v9 adds `initial_sl` with source and confidence, guarded by a write-once trigger and captured by
  `log_trade` at order send.
- Backfill (research copy only): mt5_order 799 (high), journal 57 (low), sl_events 0. **1,764 stay unknown** and
  are excluded.

**A-6. Partial closes** (`trade_ledger.py`)
- Before: for 94 multi-exit positions, the DB `realized_pnl` covers only one partial.
- After: positions are rebuilt from `position_id`, with volume-weighted R on the original risk. 887 positions
  reconcile within $0.01; the 94 are flagged.

**A-7. Historical currency conversion** (`trade_ledger.Converter`)
- Before: no historical conversion existed.
- After: the at-or-before M1 quote, max gap 5 minutes (72 hours across a weekend), otherwise `unresolved`; never
  today's rate. 0 unresolved.

### A1. The swap fix is incomplete in the research re-runs (found after the freeze; reported, not re-run)

`tools/research/data.specs()` reads `D:\HM_V5.0\HM_scalp_impl\data\market`.
- `real/broker_specs.json` (plain `EURUSD`, `USDJPY` and so on, **swap_mode 1**) takes precedence over
  `research/broker_specs_fresh.json` (the traded `EURUSD#` and so on, **swap_mode 0**). The rates are identical.
- So the cost-fixed Phase A and TSMOM runs still charge FX swap. Only metals (mode 0 in both files) were
  corrected.
- Indicative effect, read from the report's own columns and not evaluated: with FX swap set to 0, TSMOM would
  have 6 of 16 symbols net positive (EURUSD +6.1%, USDJPY +37.7%), up from 4 of 16. That still fails the "at
  least half the symbols" rule. The book DSR is unknown.
- Fixing the precedence and re-running needs a **new preregistration**: the frozen rule allows no change after
  seeing results.

**Update, same day: fixed and re-run** (`reports/COSTFIX2_PREREG_2026-12-03.md`, frozen
`research_out/prereg/FREEZE_2026-12-03b.json` at 06:56:39Z).

The problem went deeper than spec precedence. For the 7 FX majors, the M5 15-year and M1 histories and the
specs all came from XM's plain symbols:
- plain symbols have swap on and about 2x the spread (EURUSD 21 vs 11 points);
- the account trades the `#` symbols.

Root cause: `jarvis/data/mt5_history.resolve_broker_symbol` returned the plain name whenever it exists. It now
tries the account's `BROKER_ALIASES` first (test added). The live engine does not use this resolver.

Data:
- Real `#` history was fetched into a separate root, `D:\HM_V5.0\market_traded`; the frozen originals are
  untouched.
- AUDUSD# and NZDUSD# have no intraday history before 2018-09-28. Before that date (prereg amendment A, decided
  before any run), they use the plain symbol's real prices with the `#` median spread, keeping the sample
  identical.
- Pre-2019 `#` spreads are filled from the symbol's own later median, the loader's existing method.

| run | Phase A pass | TSMOM net Sharpe (252) | DSR | years + | symbols + | verdict |
|---|---|---|---|---|---|---|
| original (swap mode 0 charged, plain FX) | 0/49 | −0.47 | 0.005 | 7/19 | 4/16 | REJECT |
| cost fix 1 (metals fixed, FX still plain) | 0/49 | −0.35 | 0.033 | 7/19 | 4/16 | REJECT |
| **cost fix 2 (traded `#` FX)** | **0/49** | **−0.06** | **0.223** | **10/19** | **5/16** | **REJECT** |

Cost fix 2 changed 24 Phase A configs, all FX-touching:
- S2 losses shrank by about a quarter, but they are still −16% to −51%/yr.
- D2, W2, S3 and S5 improved by 0.1–1.4%/yr.
- S1 was slightly worse (−0.78 → −0.90%/yr).
- H2 L252 is now +0.08%/yr, t 0.06, 7/14 years, holdout +1.21. It passes only its holdout sub-check.
- The best config overall is still X1 L126 at +1.63%/yr, t 0.68, unchanged.

TSMOM:
- USDJPY is now net +58.5% over 19 years.
- The other FX pairs are negative on the price leg itself (gross −8% to −50%). Note that `#` D1 history gives
  EURUSD gross −7.9%, against +10.8% on plain D1.

**Conclusion:** charging the right instrument roughly halves FX costs, and removes FX swap, on this account. It
still leaves no config or book that passes its preregistered rule.

### A2. Unit mismatches found but not changed (live risk path; needs approval)

MT5 `order_calc_profit` vs the symbol registry's money per price unit:
- GER40: −7.41% (tick-value maths agrees with the registry).
- UK100: −23.08%.
- USDCHF: +1.47%.
- USDJPY: +1.13%.

This affects live position sizing and `net_r_multiple` on those symbols.

## B. Statistically supported improvements

**None.** Each candidate was judged against its frozen acceptance rule.

**Exit variants.** Development data: 574 bot trades with a verified initial SL, replayed on real M1 bars. Fills
use bid/ask. Ambiguous bars use MT5 ticks, otherwise stop first. Gaps fill at the open, with 0.5 pip of stop
slippage.

| | first half mean R [95% CI] | second half | all: PF / max DD R / capture |
|---|---|---|---|
| actual live | −0.217 [−0.334, −0.092] | −0.141 [−0.222, −0.062] | 0.53 / 102.6 / 0.14 |
| fixed SL/TP | −0.225 [−0.397, −0.036] | −0.195 [−0.334, −0.035] | 0.68 / 141.1 / 0.46 |
| BE at 1R | −0.276 | −0.209 | 0.56 / 139.6 / 0.45 |
| trail 1R | −0.244 | −0.226 | 0.57 / 135.3 / 0.53 |
| partial at 1R | −0.241 | −0.205 | 0.59 / 128.2 / 0.49 |
| looser lock | −0.198 | −0.224 | 0.65 / 130.9 / 0.50 |

- No candidate beats the live exits in both halves without a worse drawdown. **Rejected.**
- Each candidate had 0–2 ambiguous bars.
- 36 live winners reached +1R and ended near 0R.
- On the diagnostic data (184 trades), every candidate made +0.04 to +0.08R, but every CI spans 0. Actual live
  was −0.053 [−0.155, 0.052]. This is inconclusive and does not override the development rejection.

**Corrected probability gate.** Diagnostic counterfactual on the journal from 2026-11-16.
- 674 setups were rejected only by the probability-family gates. They earned **−0.130R [−0.218, −0.036]**, so the
  old gates were right to block them.
- The consistent gate newly admits **0** of them:
  - 382 have target RRs of 2.3–2.85, where no base rate was measured (only 1.5R and 2.0R exist), and the gate
    refuses to borrow one.
  - 70 are rejected because "history does not support break-even at this RR".
- Acceptance needs net R ≥ 0, with a CI, on newly admitted setups. With n = 0 it is **inconclusive**.
- Its effect on setups that are currently ready was not measured.

**Research re-runs with corrected costs.** Judged by the unchanged preregistered verdict
(`tools/research/verdict.py`).
- Phase A: **0/49 pass**, the same as before.
  - 11 configs changed, all in multi-day families: H1/H2 gained about +0.3 to 0.4%/yr, W2 about +0.2 to 0.4%/yr.
  - H2 L252 now passes its holdout sub-check (−0.12 → +0.18) but still fails the others.
  - Walk-forward t for W2, H1 and H2 improved (e.g. W2 −1.48 → −0.41) but stays below the thresholds.
- TSMOM (252-bar, preregistered): **REJECT**, unchanged.
  - Net Sharpe −0.47 → **−0.35**; gross +0.17.
  - DSR 0.005 → 0.033; 7 of 19 years positive; 4 of 16 symbols positive.
- Gold is the clear beneficiary: XAUUSD net went from +26.3% to +71.7% over 19 years, and XAGUSD is now +70.6%
  net. Costs are now about 0% of gross for both.

## C. Inconclusive and negative findings (all of them)

**Engine-ready setups** (diagnostic, 283)
- Raw: +0.068R [−0.112, 0.254].
- Clustered by symbol-day (37 clusters): −0.010R [−0.367, 0.407].
- No evidence of edge either way.

**Rejected setups by number of failed gates** (diagnostic)
- 1 failed gate: +0.100R (n = 3,078).
- 2–7 failed gates: −0.05 to −0.23R.

**Sole-failure gates that look profitable** (diagnostic, already inspected). 47 gates were tested, and none of
these survives a multiple-comparison adjustment.

| gate | setups | symbol-day clusters | clustered mean R [95% CI] | concentration |
|---|---|---|---|---|
| Gold Trend Following Alignment | 134 | **9** | +0.98 [0.30, 1.58] | all XAUUSD |
| Metals Premium/Discount | 106 | 12 | +0.82 [−0.03, 1.67] | |
| Valid Stop Loss Distance | 48 | 3 | | |
| Premium/Discount Alignment | 576 | 46 | +0.16 [−0.13, 0.50] | |

Nine days of one gold rally is a hypothesis for the forward shadow, not evidence. Loosening any of these gates
is **not supported**.

**Gates that blocked losers** (sole failure, mean R of the blocked setups)
- Macro MTF Alignment: −0.233R (n = 392).
- Trend Not Exhausted: −0.348R (114).
- Calibrated Win Prob: −0.096R (519).
- Positive EV: −0.917R (34).
- Index Trend Alignment: −0.425R (43).

**Honest base rates**
- The engine's own candidate setups (SWING H1, 365 days) lose even at zero cost. Example: AUDUSD wins 32.9% at
  1.5R, −0.18R gross.
- No fitted calibration model exists (an earlier isotonic refit found 0 of 20 symbols with skill), so
  `p_calibrated` is the pooled base rate.
- Asset-class × style pooling is not available, because the audit measured only SWING H1.

**Bot trades with a verified initial SL** (development): 591 trades, mean −0.18R.

**Measured vs spec swap**
- On this account the two scenarios coincide: apart from the mode-0 symbols, no symbol has a non-zero spec rate
  together with at least 10 measured nights at $0.
- BTC: actual −$358.66 vs −$269.48 at spec.
- A zero measured here is never assumed for another account or for the future.

**Slippage**
- Market-order slippage cannot be measured, because the requested price is not recorded.
- Pending-order fills were mostly favourable.
- The exit study uses a fixed, conservative 0.5 pip on stops for every candidate.

**Risk of ruin**: not computed. No candidate has a positive expectancy to size, so at the planned risk the risk
of ruin tends to 1 for every candidate.

**Frequency**: 826 bot positions on 44 active days in development (about 19 per active day), 209 on 21 days in
diagnostic.

## Deviations from the plan and items not run

- **mode_evidence v3 was not run.** It takes hours and promotes into `data/models`. It is left to the operator:
  `tools/revalidate.py --no-promote`.
- **Live R still uses `sl`.** `performance.net_r_multiple` and Auto-tune still read `executed_trades.sl`.
  Switching them to `initial_sl` needs a live backfill and your approval. New trades already capture
  `initial_sl`.
- **Incident: the live DB was migrated at import.** Importing `jarvis.data.database` builds the `TRADE_DB`
  singleton, which migrates `data/jarvis_history.db` at import time (existing behaviour). My imports moved it
  from schema v8 to v9, adding three NULL columns and the write-once trigger.
  - Data is unchanged: 2,620 rows, same max id, 0 `initial_sl` values.
  - The v8 backup and its hash manifest are in `D:\HM_V5.0\backups\2026-12-03\`.
  - The change is additive and was left in place, since any import would re-apply it.
- **Slippage units were not unified across harnesses**, because market slippage cannot be measured.
- **The forward shadow has not started.** The engine must be restarted to journal `consistent_gate`; that needs
  approval and must fall outside 22:30–01:30 UTC.
  - The rule is frozen: evaluate at 8 weeks or n_eff ≥ 200 resolved outcomes per group.
  - Otherwise the result is inconclusive, with no extension and no tuning.
- **Test suite: 4,411 passed, 0 failed**, 30 skipped, 1 xfailed, in 8 minutes.
  - DB files that changed during the run:
    - `jarvis_circuit_state_paper.db`: a known test side effect.
    - `markets.db`: +44 chain snapshots and +7 ledger rows from the running market service.
    - `jarvis_users.db`: same row count.
  - `jarvis_history.db` is unchanged (2,620 rows), and nothing under `config/` changed.
- **Test suite after the resolver fix: 4,433 passed, 8 failed.** All 8 were in `TestAgainstRealData`, caused by
  `tools/tsmom_study.py` creating the gitignored cache folder `data/market/real` (D1 bars only). That folder
  switches those tests on, and they expect a full M5 cache.
  - The cache was moved to `D:\HM_V5.0esearch_out	smom_d1_cache\`.
  - `test_backtest_optimizer.py` then gave 45 passed, 12 skipped, so there are 0 code failures.
  - Side effect to know: any TSMOM run recreates that folder.

## Approval items (none of these has been done)

1. ~~Fix the research spec precedence so the traded `#` spec wins, then re-run Phase A and TSMOM under a new
   preregistration.~~ Done (approved by the user; see A1 update). Still 0/49 and REJECT.
2. Enable `gates.consistent_probability_gates`. This is a consistency clean-up, not a profit lever: on the
   diagnostic data it admits nothing.
3. Restart the engine (outside 22:30–01:30 UTC) so the journal records `consistent_gate`. This starts the forward
   shadow.
4. Correct the registry money values for GER40, UK100, USDCHF and USDJPY (affects live sizing).
5. Backfill `initial_sl` in the live DB from MT5 orders, then switch live R and Auto-tune to it.
6. Run mode_evidence v3 (`--no-promote`).

## Artefacts

- `research_out/cost_audit/`:
  - `ledger.parquet`, `ledger_summary.json`
  - `exit_study_{dev,diag}.{json,parquet}`
  - `counterfactual_diag.parquet`
  - `consolidated.json`, `consolidated_runs.log`
- `research_out/cost_reality/XMGlobal-MT5_5_101059540_{measured,spec_*}.json`
- `D:\HM_V5.0\research_out\phase_a_costfix\verdict.json`
- `reports/TSMOM_STUDY_COSTFIX_2026-12-03.md`
- Backups: `D:\HM_V5.0\backups\2026-12-03\` (originals and hashes).
- Research copies: `D:\HM_V5.0\research_copies\2026-12-03\` (copies plus the MT5 snapshot).
- New and updated tests:
  - `test_trade_math`
  - `test_consistent_gate`
  - `test_trade_ledger`
  - `test_counterfactual_attribution`
  - `test_backtest_cost_integrity`
