# Style redesign: Phase A results (2026-12-02)

Pre-registration: `reports/STYLE_REDESIGN_PREREG_2026-12-02.md`, commit 5811385 (08:55) plus addendum 1 (74cbdba), both committed before any run. Code: `tools/research/{studies,verdict,overlays}.py` (study code committed at fd384a9 before it ran). Raw output: `D:\HM_V5.0\research_out\phase_a\`.

## Verdict
**0 of 49 new configs and 0 of 24 overlays pass the pre-registered gate.** No new strategy module goes live. The live sleeves (gold Asia, USDJPY carry, IBS US500/NAS100) stay as the only modules.

What was tested, across five styles:
- **SCALP (20 configs, M1/M5):** every rule loses after XM costs. The M1 overshoot fade loses 21–67 %/yr per unit, because it trades several times a day and the spread is charged each time.
- **DAY_TRADING (8):** the index cash-session leg is the only positive one (+1.5 %/yr, t 0.69). The Asia-range London breakout loses in every variant (t −4.8 to −7.8).
- **SWING (4):** H1 pairs (EURUSD/GBPUSD, AUDUSD/NZDUSD, US500/NAS100, gold/silver) lose in every variant. The carry basket was excluded before running: there is no historical swap series.
- **H4_SWING (7):** volatility-compression breakouts are flat to negative. The risk-parity trend book loses after swap.
- **D1_SWING (10):** cross-sectional index momentum is best long-only at 126 days (t 0.68, negative holdout). D1 index pairs lose.

Every best config sits far below t 2. Deflated Sharpe (each style counts all its configs) is at most 0.12 everywhere. No config reaches t ∈ [1, 2) with a positive holdout, so the pre-registered near-miss ensemble (A3) is empty. The fresh-symbol check (gate line 4) applies only to configs that pass lines 1–3; none does.

## Findings that matter more than the verdict
1. **The minimum lot, not the strategy, decides the risk at $449.**
   - Gold's 0.01 lot is about $3,639 of exposure (8× the account).
   - USDJPY's 0.01 lot is about $1,000; US500's 0.1 lot about $736.
   - Replaying the three sleeves that trade real today on $449 since 2016-10 (minimum lots, today's prices, no compounding): **worst day −8.7 %, worst month −32.7 %, losing years −54 % (2018) and −52 % (2022)**. Small per-unit edges become ±50–170 % yearly swings at that leverage.
   - IBS NAS100 needs about $1,937 of equity before its minimum lot fits the 3.5 % risk cap; the sizer correctly refuses it today.
2. **USDJPY carry has been weak since 2015:** t 0.71, +1.1 %/yr from 2015-01 (M1-period replay), against t 2.12 over the full sample. Most of its edge is 2011–2014. It trades real.
3. **The "15-year M5" files are not M5 all the way back.** MT5 back-fills daily or hourly bars where fine history is missing.
   - Real intraday bars start: FX majors 2011-12 (M5) and 2015-01 (M1); gold 2014-06 (M5) and 2015-01 (M1); silver 2018-09; every index 2016-10.
   - Intraday rules therefore had no trades before those dates. No verdict changes, but earlier reports overstated the intraday sample (gold Asia has about 11.5 years, not 15).
   - `tools/research/validate_data` now reports `true_res_from` for every file.
4. **Overlays that "improve" the backtest fail the final year.** Vol-managed gold raises OOS t from 2.23 to 3.07, but loses 17.6 % against the baseline in the holdout; the regime gate on gold behaves the same way. Meta-labeling never adds value: zero or negative paired t on all four sleeves; on NAS100 it filters nothing, because ~67 % of trades win and every probability is ≥ 0.5.
5. **M1 execution for gold** shows paired t −19 against M5. That is too large to be an execution effect; it is most likely M1 and M5 bars recording the spread differently. It fails either way and is noted, not used.

## Every config (gate lines 1, 2, 3 and 5)
| Style | Fam | Config | From | OOS ann % | t (1x) | t (1.5x) | Yrs + | Holdout % | DSR | Walk-fwd t | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| D1_SWING | X1 | L126_sidelong | 2012-06 | +1.63 | +0.68 | +0.65 | 9/14 | -7.15 | 0.08 | -0.89 | fail |
| D1_SWING | X1 | L252_sidelong | 2012-11 | +1.28 | +0.53 | +0.51 | 10/14 | -2.10 | 0.065 | -0.89 | fail |
| D1_SWING | X1 | L63_sidelong | 2012-04 | -0.44 | -0.19 | -0.23 | 7/14 | -5.74 | 0.011 | -0.89 | fail |
| D1_SWING | X1 | L126_sidels | 2012-06 | -1.57 | -1.49 | -1.57 | 4/14 | -3.88 | 0.0 | -0.89 | fail |
| D1_SWING | X1 | L252_sidels | 2012-11 | -1.73 | -1.57 | -1.63 | 3/14 | +0.33 | 0.0 | -0.89 | fail |
| D1_SWING | X1 | L63_sidels | 2012-04 | -2.35 | -2.35 | -2.45 | 4/14 | -1.64 | 0.0 | -0.89 | fail |
| D1_SWING | X2 | L120_e2.5 | 2012-11 | -1.38 | -1.90 | -1.94 | 4/14 | -1.31 | 0.0 | +0.00 | fail |
| D1_SWING | X2 | L120_e2.0 | 2012-11 | -2.17 | -2.41 | -2.46 | 2/14 | -3.95 | 0.0 | +0.00 | fail |
| D1_SWING | X2 | L60_e2.5 | 2012-05 | -1.91 | -2.49 | -2.55 | 3/14 | -0.10 | 0.0 | +0.00 | fail |
| D1_SWING | X2 | L60_e2.0 | 2012-05 | -2.77 | -3.06 | -3.13 | 2/14 | +0.17 | 0.0 | +0.00 | fail |
| DAY_TRADING | D1 | filtafterdown_legintraday | 2016-05 | +1.54 | +0.69 | +0.30 | 6/10 | -2.62 | 0.001 | +0.31 | fail |
| DAY_TRADING | D1 | filtall_legintraday | 2016-05 | +1.12 | +0.34 | -0.23 | 6/10 | -2.82 | 0.0 | +0.31 | fail |
| DAY_TRADING | D1 | filtall_legovernight | 2016-05 | -1.96 | -0.57 | -1.12 | 3/10 | +0.16 | 0.0 | +0.31 | fail |
| DAY_TRADING | D1 | filtafterdown_legovernight | 2016-05 | -1.94 | -0.83 | -1.19 | 4/10 | +2.92 | 0.0 | +0.31 | fail |
| DAY_TRADING | D2 | filtnarrow_modefollow | 2012-01 | -2.16 | -4.82 | -7.71 | 0/14 | +0.38 | 0.0 | +0.00 | fail |
| DAY_TRADING | D2 | filtall_modefollow | 2011-12 | -3.77 | -5.11 | -8.38 | 1/15 | -0.43 | 0.0 | +0.00 | fail |
| DAY_TRADING | D2 | filtnarrow_modefade | 2012-01 | -2.27 | -6.02 | -9.42 | 1/14 | -6.93 | 0.0 | +0.00 | fail |
| DAY_TRADING | D2 | filtall_modefade | 2011-12 | -4.99 | -7.79 | -11.53 | 1/15 | -11.01 | 0.0 | +0.00 | fail |
| H4_SWING | H1 | S120_sidelong | 2012-07 | -0.39 | -0.38 | -0.51 | 6/14 | +5.93 | 0.12 | -0.25 | fail |
| H4_SWING | H1 | S250_sidelong | 2012-12 | -0.65 | -0.66 | -0.78 | 5/14 | +4.80 | 0.074 | -0.25 | fail |
| H4_SWING | H1 | S120_sideboth | 2012-06 | -1.82 | -1.26 | -1.42 | 4/14 | +8.92 | 0.021 | -0.25 | fail |
| H4_SWING | H1 | S250_sideboth | 2012-11 | -2.08 | -1.49 | -1.65 | 2/14 | +9.49 | 0.012 | -0.25 | fail |
| H4_SWING | H2 | L252 | 2012-10 | -0.97 | -0.75 | -0.83 | 7/14 | -0.12 | 0.062 | -1.12 | fail |
| H4_SWING | H2 | L126 | 2012-05 | -1.32 | -1.03 | -1.14 | 6/14 | -4.20 | 0.033 | -1.12 | fail |
| H4_SWING | H2 | L63 | 2012-02 | -2.73 | -2.12 | -2.26 | 4/14 | -6.53 | 0.002 | -1.12 | fail |
| SCALP | S1 | H60_N15 | 2015-01 | -0.78 | -2.28 | -3.85 | 3/11 | -2.63 | 0.0 | +0.00 | fail |
| SCALP | S1 | H30_N15 | 2015-01 | -0.80 | -3.20 | -5.33 | 3/11 | -1.97 | 0.0 | +0.00 | fail |
| SCALP | S1 | H60_N5 | 2015-01 | -1.03 | -3.47 | -4.67 | 2/11 | -0.92 | 0.0 | +0.00 | fail |
| SCALP | S1 | H30_N5 | 2015-01 | -1.04 | -4.07 | -5.47 | 0/11 | -0.96 | 0.0 | +0.00 | fail |
| SCALP | S2 | H30_k4 | 2015-01 | -21.00 | -44.08 | -63.46 | 0/11 | -15.48 | 0.0 | +0.00 | fail |
| SCALP | S2 | H15_k4 | 2015-01 | -23.83 | -56.88 | -77.41 | 0/11 | -16.56 | 0.0 | +0.00 | fail |
| SCALP | S2 | H30_k3 | 2015-01 | -49.71 | -74.19 | -102.16 | 0/11 | -49.76 | 0.0 | +0.00 | fail |
| SCALP | S2 | H15_k3 | 2015-01 | -67.38 | -95.56 | -121.83 | 0/11 | -63.36 | 0.0 | +0.00 | fail |
| SCALP | S3 | M1_modecont | 2018-01 | -0.38 | -1.81 | -2.97 | 2/8 | -1.34 | 0.0 | -0.97 | fail |
| SCALP | S3 | M1_modefade | 2018-01 | -0.37 | -1.85 | -3.08 | 2/8 | +1.01 | 0.0 | -0.97 | fail |
| SCALP | S3 | M5_modefade | 2018-01 | -0.53 | -2.96 | -4.25 | 1/8 | +0.27 | 0.0 | -0.97 | fail |
| SCALP | S3 | M5_modecont | 2018-01 | -0.64 | -3.50 | -4.75 | 1/8 | -0.62 | 0.0 | -0.97 | fail |
| SCALP | S4 | T90_g0.5 | 2016-06 | -0.10 | -0.12 | -0.50 | 5/10 | -0.53 | 0.0 | -0.22 | fail |
| SCALP | S4 | Tclose_g0.5 | 2016-06 | -0.75 | -0.53 | -0.78 | 5/10 | +1.42 | 0.0 | -0.22 | fail |
| SCALP | S4 | T90_g0.25 | 2016-05 | -1.92 | -1.59 | -2.29 | 3/10 | +1.01 | 0.0 | -0.22 | fail |
| SCALP | S4 | Tclose_g0.25 | 2016-05 | -2.90 | -1.59 | -2.07 | 3/10 | +1.72 | 0.0 | -0.22 | fail |
| SCALP | S5 | H60_x0.2 | 2012-01 | -0.13 | -1.10 | -1.87 | 5/14 | -0.54 | 0.0 | -1.96 | fail |
| SCALP | S5 | H240_x0.2 | 2012-01 | -0.50 | -3.61 | -4.28 | 2/14 | -0.49 | 0.0 | -1.96 | fail |
| SCALP | S5 | H60_x0.1 | 2011-12 | -0.65 | -4.55 | -6.85 | 0/15 | -0.43 | 0.0 | -1.96 | fail |
| SCALP | S5 | H240_x0.1 | 2011-12 | -1.00 | -5.93 | -7.87 | 1/15 | -0.63 | 0.0 | -1.96 | fail |
| SWING | W2 | L480_e2.5 | 2012-02 | -0.83 | -1.75 | -2.03 | 7/14 | -3.20 | 0.004 | -1.48 | fail |
| SWING | W2 | L480_e2.0 | 2012-01 | -1.83 | -2.97 | -3.30 | 1/14 | -3.02 | 0.0 | -1.48 | fail |
| SWING | W2 | L120_e2.5 | 2011-12 | -1.74 | -3.41 | -4.44 | 1/15 | -0.59 | 0.0 | -1.48 | fail |
| SWING | W2 | L120_e2.0 | 2011-12 | -2.39 | -3.84 | -5.08 | 0/15 | -3.82 | 0.0 | -1.48 | fail |


Columns:
- **From:** the first month with trades.
- **DSR:** deflated Sharpe against all configs of the style.
- **Walk-fwd t:** OOS t of the family stream that each year trades the config with the best trailing-3-year Sharpe.

## Overlays on the live sleeves (paired against the unmodified sleeve)

| Overlay | Paired t | Holdout diff % | Variant t (1x / 1.5x) | Variant ann % | Base t / ann % | Result |
|---|---|---|---|---|---|---|
| X3_GOLD_W21 | +0.84 | -17.63 | +3.07 / +2.21 | +4.09 | +2.23 / +3.42 | fail |
| X3_GOLD_W63 | -0.36 | -17.01 | +2.54 / +1.69 | +3.15 | +2.23 / +3.42 | fail |
| A1_GOLD_metalabel | -0.44 | -19.51 | +2.67 / +2.00 | +2.95 | +2.23 / +3.42 | fail |
| A2_GOLD_a2a | +0.56 | -13.31 | +3.04 / +2.31 | +3.89 | +2.23 / +3.42 | fail |
| A2_GOLD_a2b | -2.63 | -11.75 | +0.56 / +0.02 | +0.62 | +2.23 / +3.42 | fail |
| M1EXEC_GOLD | -19.05 | -0.70 | +2.55 / +1.58 | +4.63 | +2.90 / +5.27 | fail |
| X3_USDJPY_W21 | +0.60 | -0.55 | +2.02 / +1.50 | +3.50 | +2.12 / +2.96 | fail |
| X3_USDJPY_W63 | +1.23 | -1.18 | +2.36 / +1.85 | +3.93 | +2.12 / +2.96 | fail |
| A1_USDJPY_metalabel | -2.19 | -0.62 | +0.13 / +0.06 | +0.06 | +2.12 / +2.96 | fail |
| A2_USDJPY_a2a | -1.69 | +0.15 | +1.34 / +0.89 | +1.41 | +2.12 / +2.96 | fail |
| A2_USDJPY_a2b | -0.93 | -1.49 | +2.03 / +1.74 | +2.07 | +2.12 / +2.96 | fail |
| M1EXEC_USDJPY | -0.24 | -0.03 | +0.71 / +0.28 | +1.11 | +0.71 / +1.12 | fail |
| X3_IBS_US500_W21 | -1.43 | -0.26 | +1.52 / +1.35 | +3.53 | +2.46 / +6.06 | fail |
| X3_IBS_US500_W63 | -1.94 | +2.79 | +1.33 / +1.17 | +2.93 | +2.46 / +6.06 | fail |
| A1_IBS_US500_metalabel | +0.33 | -5.07 | +2.85 / +2.70 | +6.39 | +2.46 / +6.06 | fail |
| A2_IBS_US500_a2a | -0.98 | -6.73 | +2.65 / +2.50 | +4.23 | +2.46 / +6.06 | fail |
| A2_IBS_US500_a2b | -1.66 | -5.78 | +1.83 / +1.74 | +3.46 | +2.46 / +6.06 | fail |
| M1EXEC_IBS_US500 | +1.41 | +0.00 | +2.35 / +2.22 | +7.25 | +2.30 / +7.11 | fail |
| X3_IBS_NAS100_W21 | -1.70 | -5.59 | +2.48 / +2.32 | +6.66 | +3.33 / +10.55 | fail |
| X3_IBS_NAS100_W63 | -2.27 | -9.68 | +2.33 / +2.17 | +5.82 | +3.33 / +10.55 | fail |
| A1_IBS_NAS100_metalabel | +0.00 | +0.00 | +3.33 / +3.19 | +10.55 | +3.33 / +10.55 | fail |
| A2_IBS_NAS100_a2a | -1.16 | -11.29 | +3.62 / +3.47 | +7.87 | +3.33 / +10.55 | fail |
| A2_IBS_NAS100_a2b | -2.83 | -5.36 | +1.89 / +1.81 | +4.26 | +3.33 / +10.55 | fail |
| M1EXEC_IBS_NAS100 | +1.35 | +0.00 | +3.25 / +3.12 | +13.05 | +3.18 / +12.81 | fail |

Overlays:
- **X3:** vol-managed scaling.
- **A1:** meta-labeling (purged 5-fold CV, embargo 1 % of samples).
- **A2a / A2b:** regime gates on volatility / efficiency ratio.
- **M1EXEC:** the same rule filled and stopped on M1 (compared from 2015-01, or 2016-10 for indices).

## What this means for the redesign plan
- **Phase B** (platform, per-module modes) still applies, but it carries only the existing four sleeves plus the legacy engine (switchable, shadow-judged).
- **"Real" for a failed module** stays available behind the confirm-unproven switch, as you chose. Every module built from this list would be marked FAILED.
- **Account risk is the urgent issue,** not strategy choice. At $449 the minimum lots alone imply about −50 % years.
  - **Before any new real module,** pick one of these, all user decisions:
    - lower per-sleeve concurrency (e.g. at most one real position);
    - keep gold in shadow until equity can absorb its 8× notional;
    - add equity.
- **Research continues** (your "improve" choice). The data says the remaining room is in execution cost, not new signals. The next candidates must assume a lower-cost account, or hold longer than the cost horizon.

## Phase B: strategy-module platform (2026-12-02)
Built (branch feat/style-redesign):
- **Per-module modes:** `jarvis/forward_tests/modes.py` handles `off | shadow | real | auto` per module (`forward_tests.modes` in `config/settings.json`). Modules not listed keep their old switches, so live behaviour is unchanged: gold, IBS and USDJPY `real`, dip-buy `shadow`. `auto` runs as shadow until the Phase D allocator exists. One registry (`build_all`) replaces the per-module start-up chain in the orchestrator.
- **Kill switch:** real mode stops when a module's shadow journal shows a losing streak or a drawdown 1.5× its worst in the 2011–2026 replay. It is latched until an operator clears `data/forward_tests/kill_switch.json`; the shadow keeps running.

  | Module | Kill switch at |
  |---|---|
  | gold_asia | 15 losses or −19.3 % |
  | usdjpy_carry | 17 losses or −15.9 % |
  | index_ibs | 26 losses or −101.7 % |
  | index_dipbuy | 17 losses or −301 % |

  The bad 46-second gold row of 2026-12-01 is excluded.
- **Evidence counter:** a Wald SPRT on each module's shadow net per trade (H0 mean 0 against the replay mean; α 0.05, β 0.20). It reports only, through `modes.status()`, for Phase C and D.
- **Legacy engine per style:** `trading.engine_dispatch_styles` (empty = all) lets single legacy styles send orders under the master `engine_dispatch`. A refusal is journaled as `STYLE_DISPATCH_OFF`.
- **Counterfactual tracker:** `tools/research/counterfactual.py` replays every journaled engine setup at market on real M1 bars (journaled stop/target, time limit per style, net of costs). First run: 2026-11-18 → 12-02, 14,830 setups.
  - SCALP −0.21R and DAY_TRADING −0.04R per setup.
  - SWING +0.17R, H4_SWING +0.16R and D1_SWING +0.37R, **but almost entirely from gold and silver shorts in one 13-day gold decline** (other symbols ≈ 0R). Setups re-journaled hourly overlap, so these t-stats are not evidence. Legacy styles need months of this before any verdict.
- **Parity tests** (`tests/research/test_parity.py`, `-m research_data`): the live `signal()` of IBS (15-bar window), dip-buy (120) and USDJPY (250 H1) agree with the replay bar by bar; the USDJPY window agrees with the full-history SuperTrend on at least 99% of sampled bars.

Not built, with the reason:
- **Shared base-class migration:** no new module passed Phase A, so the four working modules were not rewritten; modes and the kill switch reach them through `modes.py` instead.
- **M1 fast loop:** no M1 module passed, so there is nothing to run on it.
- **Daily data top-up:** `python -m tools.research.fetch_history --tf M1 --append` works (about 45–80 s per symbol, since each file is rewritten), but it is not scheduled; scheduling needs your OK.

## Phase D: the allocator behind `auto` (2026-12-02)
Rules and pass criterion were pre-registered first (prereg addendum 2, commit e6f54cb). Code: `jarvis/intelligence/allocator.py` (shared by the validation and the live system). Validation: `tools/research/allocator_wf.py`.

**Verdict: FAIL.** On the walk-forward from 2015-03 to 2026-12, the allocator against the live setup (gold, USDJPY and IBS always real) gives:
- paired daily t **−2.82**;
- holdout difference **−7.08 %**;
- allocator book +3.85 %/yr, Sharpe 0.90, against baseline +5.57 %/yr, Sharpe 1.20.

**Why it failed:**
- Each module's prior came from its first 3 years only.
- Gold's first 3 years (2012-03 → 2015-03) had a slightly negative mean (−0.016 % per trade), so it started in shadow.
- Without a positive gate it could never be promoted, and it then earned well from 2015 to 2026.
- Judging rules by early history dropped the best performer: the same failure as the "best of 72 each year" walk-forward in the strategy lab.

**Second property found while testing:** the pre-registered prior (sd = |replay mean|) is tight against low-edge, high-noise rules. For gold it weighs about as much as 460 trades, so 20 trades at −0.15 % barely move it, and demotion needs a clearly bad run.

**Consequence (as pre-registered):**
- `allocator.VALIDATED = False`, so `auto` mode never sends real orders and behaves as shadow.
- The dashboard's Allocator column still shows each module's P(edge) (0.69 from the prior alone until live shadow trades accumulate) and, for auto modules, the allocator's real/shadow view with a plain-English reason.
- Changes are audited (`allocator_transition`), and switching a module to auto records its starting state.

**Not built:**
- **LLM-written explanations:** the explanation is a deterministic template. An LLM adds cost and latency without new information, and it must not hold write access anyway.
- **Ranking modules for the single real slot:** signals rarely coincide, and the first to arrive takes the slot.

**What would change the verdict:** a re-designed allocator (for example, a prior from the full research verdict instead of each module's early years) is a new hypothesis. It needs its own pre-registration and a fresh validation window: forward shadow evidence from now, not the same 2015–2026 history.

## Profit research round 2 (2026-12-02; prereg addendum 3, commit c8e653a)
Code: `tools/research/round2.py` (committed before running). R1 is in `research_out/phase_a/r1_cost_breakeven.csv`.

### R1. Cost break-even: a cheaper account would not unlock the failed rules
- **Even at zero trading cost,** 44 of the 49 Phase A configs show no meaningful edge (OOS t < 1.5). Their failure was not just XM's spread.
- **The one exception is the M1 overshoot fade (S2).** It has a real gross edge: t 9.6 and +5.3 %/yr per unit before costs, at k3/H15. But its costs are ~73 %/yr, so it would only pay at **about 7 % of XM's cost**, out of reach for a retail account.
- **The live sleeves already pass at full XM cost** (break-even multiple 1.0). Half the cost would add roughly +1.3 %/yr to gold, +0.6 to USDJPY and +0.4 to IBS.

### R2. Lower-turnover variants: none pass (paired gate)
| Variant | Paired t | Holdout diff % | Variant t / ann % (base) |
|---|---|---|---|
| L1 IBS entry < 0.15 | −2.10 | −5.63 | 2.60 / 5.65 (3.18 / 8.31) |
| L2 IBS exit only above prior high | −0.65 | −5.98 | 2.40 / 7.33 |
| L3 USDJPY SuperTrend(20,4) H1 | **+1.53** | −0.30 | **3.18 / 4.67** (2.12 / 2.96) |
| L4 USDJPY SuperTrend(10,3) H4 | +0.28 | +2.44 | 2.30 / 3.38 |
| L5 gold only above SMA20 | −2.53 | −11.73 | 0.72 / 0.82 (2.23 / 3.42) |
| L6 gold exit 16:30 | −0.13 | +7.96 | 1.50 / 3.22 |

L3 is the nearest miss. It would need forward shadow evidence; under this pre-registration it must not be re-tested on the same history.

### R3. Literature effects: none survive XM costs and swap (7 configs, DSR over 7)
| Family | Best config | OOS t | Holdout % | Note |
|---|---|---|---|---|
| FX cross-sectional momentum (Menkhoff 2012) | L21 | −1.50 | −3.38 | All negative; swap |
| Turn-of-month (Lakonishok & Smidt 1988) | k1 | 0.52 | +9.53 | Weak since 2011 |
| Pre-holiday (Ariel 1990) | — | 0.05 | +0.23 | None |
| Halloween (Bouman & Jacobsen 2002) | — | 1.04 | +0.61 | Fresh EU t 0.87; swap ×2 passes |

### R4. Account size: the real lever, and a warning about gold at $449
Replay since 2016-10 (all sleeves have real intraday bars from then), at today's prices and lot sizes, with simple (non-compounded) sums:

| Equity | Sizing | Sleeves | Leverage | Worst month % | Worst year % | Max drawdown % |
|---|---|---|---|---|---|---|
| $449 | min lot | gold, USDJPY, IBS US500 | 12.0× | −32.7 | −54.2 | **−93.0** |
| $1,000 | min lot | same | 5.4× | −14.7 | −24.3 | −41.8 |
| $2,000 | min lot | + IBS NAS100 | 4.0× | −14.7 | −32.0 | −49.9 |
| $5,000 | min lot | all four | 1.6× | −5.9 | −12.8 | −19.9 |
| $10,000 | min lot | all four | 0.8× | −2.9 | −6.4 | −10.0 |

Each live sleeve alone at $449 and minimum lot:

| Sleeve | Leverage | Worst month % | Worst year % | Max drawdown % |
|---|---|---|---|---|
| **Gold** | 8.1× | −41.8 | −61.7 | **−92.8** |
| USDJPY | 2.2× | −8.5 | −7.7 | −23.6 |
| IBS US500 | 1.6× | −12.4 | −23.0 | −33.8 |

The %/yr figures (e.g. +67 %/yr at $449) are leverage applied to today's notional and are not forecasts; the drawdown columns are the point.

**Gold's 0.01 lot (~$3,640 of exposure) is what makes the $449 book capable of a −90 % path.** The one-position cap does not remove it, because whichever signal comes first takes the slot.

### What this round means
1. No new rule, variant or literature effect earns a place. The search space reachable from XM data at XM costs is now well covered: about 60 more configs this session on top of Phase A.
2. **The largest lever on profit is risk, not signals:**
   - At $449, setting gold to **shadow** leaves USDJPY and IBS US500, with a worst replay drawdown around −34 % instead of −93 %.
   - At about $5,000 of equity, all four sleeves at minimum lot have a replay worst year of −13 %.

   Both are operator decisions (System › Strategies sets gold's mode; equity is yours).
3. Next evidence comes from forward shadow journals, not more backtests on the same history. USDJPY SuperTrend(20,4) is the one variant worth a shadow run if you want it.

## Gold Asia dynamic multi-timeframe prediction (prereg addendum 4; code `tools/research/gold_mtf.py`)
- **Features at the 01:00 entry:** D1 trend, H4 and H1 momentum, the prior US session return, volatility regime, EURUSD over 24 h, prior-day IBS and weekday.
- **Fitting:** the model is refit every year on earlier trades only. Out-of-sample from 2016 on real M5.

| Variant | Taken % | OOS t (base 2.59) | Ann % (base 5.01) | Paired t | Holdout diff % | DSR | Result |
|---|---|---|---|---|---|---|---|
| V1 L2 logistic | 51.9 | 4.72 | 6.30 | 0.92 | **−18.26** | 1.00 | fail |
| V2 ridge | 61.6 | 3.76 | 5.44 | 0.34 | −15.46 | 0.99 | fail |
| V3 D1 & H4 both up | 34.7 | 1.19 | 1.43 | −2.37 | −11.78 | 0.35 | fail |

**Verdict: nothing ships.**
- V1's higher stand-alone t comes from taking half the trades (lower variance), not from better trades: the paired gain is t 0.92.
- In the holdout year it would have **lost 18 % against taking every trade**, because it skipped much of gold's 2025–26 rally.
- Multi-timeframe prediction does not improve gold Asia; the unfiltered rule stays live.
