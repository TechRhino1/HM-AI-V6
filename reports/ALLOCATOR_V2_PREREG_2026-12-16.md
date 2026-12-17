# Pre-registration: allocator v2 — full-verdict prior with a fixed fresh-data weight

**Status: PRE-REGISTERED — written 2026-12-16T06:12:16Z, before any v2 code was written or run.**
Any change to a formula, threshold, window or pass rule below requires a new document and a
fresh data window. This file is the contract; the code must match it.

## 1. Why a v2 is needed (diagnosis on already-known data)

The Phase D allocator (`jarvis/intelligence/allocator.py`, pre-registered in
`STYLE_REDESIGN_PREREG_2026-12-02.md` addendum 2) failed its walk-forward: paired daily
t **−2.82**, holdout **−7.08 %**, allocator +3.85 %/yr vs baseline +5.57 %/yr
(`STYLE_REDESIGN_RESULTS_2026-12-02.md`, Phase D). Two causes were recorded there:

1. Each module's prior came from **its first three years** of trades. Gold's first three years
   (2012-03 → 2015-03) had a slightly negative mean (−0.016 %/trade), so gold started in
   `shadow` and, with no positive gate, could never be promoted — it then earned well from
   2015 to 2026.
2. The prior standard deviation was `|replay mean|` (v1), which for gold weighed about as
   much as **460 trades**. Twenty fresh trades at −0.15 % barely moved the posterior, so
   demotion needed an implausibly bad run.

The same report states the remedy as a **new hypothesis**: a prior from the *full research
verdict* rather than each module's early years, validated only on **fresh forward evidence**,
not on 2015–2026 again.

## 2. Frozen cutover and fresh window

- **Cutover instant:** `2026-12-16T06:12:16Z`, written once to
  `data/forward_tests/allocator_v2_cutover.json`.
- **Fresh trade:** a row in `data/forward_tests/<module>_shadow.jsonl` with
  `entry_utc >= cutover`, a numeric `net_pct`, and not in `modes.EXCLUDED_ROWS`.
- The fresh window starts **now**. No replay, no backtest, and no journal row dated before
  the cutover may enter Gate 2. Gate 1 explicitly uses the historical replay and is a
  deterministic bug-fix check, not an edge claim.

## 3. Hypothesis H

A prior centred on the **full 2011–2026 research replay mean** (50 % optimism haircut,
retained from v1) with its weight **fixed at 30 equivalent fresh trades**, and research-PASSED
modules **starting in `real`**, will:

- keep every research-PASSED module real through the historical replay (v1 demoted gold on
  early-window noise); and
- still demote a module when *fresh* evidence clearly turns negative; and
- produce an allocator book no worse than the always-real baseline on fresh data.

## 4. Prior (fixed)

For module `m`, from `jarvis.forward_tests.modes.REPLAY[m]` and `GATE[m]`:

- `m0 = 0.5 × REPLAY[m]["mean_pct"]` — the same 50 % haircut as v1.
- `sigma = REPLAY[m]["sd_pct"]`.
- `s0 = sigma / sqrt(30)` — **PRIOR_N = 30** equivalent fresh trades. (v1 used
  `s0 = |mean|`, thousands of trades; v2 fixes the weight explicitly.)
- Posterior: normal–normal, `P(mu > 0) = Φ(mean_post / sd_post)`.

Values from the shipped `modes.REPLAY`: gold_asia mean 0.0200 sd 0.4286; usdjpy_carry
0.0385 / 0.5907; index_ibs 0.1506 / 1.6638; index_dipbuy 1.6914 / 5.7206.

## 5. State rules (fixed; auto modules only)

- **Start:** `real` if `GATE[m] == "PASSED"`, else `shadow`. (v1 started real only if the
  early-window mean was positive; this is the change under test.)
- **real → shadow:** at least **20** fresh trades and `P(mu > 0) < 0.20`.
- **shadow → real:** `GATE[m] == "PASSED"` and at least **40** fresh trades and
  (`P(mu > 0) > 0.90` or SPRT verdict `edge`).
- **Never auto-real:** `GATE[m] == "FAILED"` modules and legacy styles.
- **Kill switch always wins:** `modes.tripped(m)` overrides to shadow; its shadow keeps running.
- **No fractional weights:** at ~$449 each module trades the minimum lot and
  `max_real_positions` = 1, so a module is real or not.

**SPRT v2:** Wald on fresh net % with `mu = m0` (v2 prior centre), `sigma = REPLAY sd`,
accept edge at `ln(0.80/0.05)`, reject at `ln(0.20/0.95)` (same α/β as v1).

## 6. Validation — two gates, both required

### Gate 1 — bug-fix check (historical replay; runnable now, no edge claim)
Run the v2 state machine over each module's full replay trade stream
(`research_out/phase_a/SLEEVE/<part>_M5_trades.parquet`, ordered by `exit`, state applies from
the next day). **Pass:** every research-PASSED module stays `real` for the whole replay
(zero unjustified demotions). v1 fails this; this gate tests only the regression, not profit.

### Gate 2 — fresh evidence (accumulates from the cutover)
- Daily net-% stream per module from fresh shadow rows, keyed by `exit_utc` date.
- State decided on day `d` applies from `d+1`; neither book counts the initial day.
- **Allocator book:** equal-weight mean of the daily streams of modules currently `real`.
- **Baseline:** equal-weight mean of the three research-PASSED modules always real.
- **Holdout:** the last **20 % of fresh days** by date.
- **Pass:** paired daily difference (allocator − baseline) t **≥ 2.0** on the earlier fresh
  days **and** holdout difference **≥ 0**.
- **Minimum sample for a verdict:** ≥ **60 distinct fresh days** and ≥ **40 fresh trades per
  module**. Below that, the verdict is `INSUFFICIENT_EVIDENCE` — not pass, not fail — and the
  tool is re-run later. No threshold is relaxed to force a verdict.

## 7. Consequences (fixed before any run)

- **Until both gates pass:** `VALIDATED` stays `False`, `auto` sends no real orders, and v2 is
  a shadow-only research view. No config, gate, or order path is changed by the study.
- **If Gate 1 or Gate 2 fails:** nothing changes. No re-cut of the data, no threshold tuning,
  no second run on the same window.
- **If both pass:** the result is reported; switching `allocator.VALIDATED` and the modules to
  `auto` is an explicit operator decision, not an automatic code action.

## 8. Files (created after this pre-registration)

- `jarvis/intelligence/allocator_v2.py` — frozen rules, fresh-journal reader, shadow-only view.
- `tools/research/allocator_v2_validate.py` — Gate 1 and Gate 2 runner; writes JSON, never config.
- `tests/test_allocator_v2.py` — pins the formulas and rules to this document.
